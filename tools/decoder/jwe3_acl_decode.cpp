#include <acl/core/ansi_allocator.h>
#include <acl/core/compressed_tracks.h>
#include <acl/core/compressed_database.h>
#include <acl/core/hash.h>
#include <acl/core/impl/debug_track_writer.h>
#include <acl/decompression/decompress.h>
#include <acl/decompression/database/database.h>
#include <acl/decompression/database/database_settings.h>
#include <acl/decompression/database/impl/debug_database_streamer.h>

#include <rtm/qvvf.h>
#include <rtm/quatf.h>
#include <rtm/scalarf.h>
#include <rtm/vector4f.h>

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

namespace {

constexpr uint32_t k_acl_tag = 0xAC11AC11;
constexpr uint32_t k_db_tag  = 0xAC11DB01;

// JWE3 strips per-frame detail into an ACL database whose bulk data ships in the
// OVL _L0/_L1 LOD streams. cobra-tools appends those streams to the extracted
// .manis, so we can recover them from the same file. Without binding them, clips
// decode from coarse retained frames only and animations import ~10x too stiff.
struct DbSettings : public acl::default_database_settings {};
struct TrackSettings : public acl::decompression_settings {
    using database_settings_type = DbSettings;
};

struct AlignedFree {
    void operator()(uint8_t* ptr) const { _aligned_free(ptr); }
};

struct Blob {
    size_t file_offset;
    uint32_t size;
    std::unique_ptr<uint8_t, AlignedFree> bytes;
    const acl::compressed_tracks* tracks;
};

uint32_t read_u32(const uint8_t* ptr) {
    uint32_t value;
    std::memcpy(&value, ptr, sizeof(value));
    return value;
}

std::vector<uint8_t> read_file(const std::string& path) {
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input)
        throw std::runtime_error("could not open input file");
    const auto size = input.tellg();
    input.seekg(0);
    std::vector<uint8_t> bytes(static_cast<size_t>(size));
    if (!input.read(reinterpret_cast<char*>(bytes.data()), size))
        throw std::runtime_error("could not read input file");
    return bytes;
}

std::vector<Blob> find_blobs(const std::vector<uint8_t>& file) {
    std::vector<Blob> result;
    for (size_t magic = 8; magic + 4 <= file.size(); ++magic) {
        if (read_u32(file.data() + magic) != k_acl_tag)
            continue;
        const size_t start = magic - 8;
        const uint32_t size = read_u32(file.data() + start);
        if (size < 32 || start + size > file.size())
            continue;
        auto* aligned = static_cast<uint8_t*>(_aligned_malloc(size, 16));
        if (!aligned)
            throw std::bad_alloc();
        std::memcpy(aligned, file.data() + start, size);
        auto* tracks = reinterpret_cast<const acl::compressed_tracks*>(aligned);
        const auto error = tracks->is_valid(true);
        if (error.any()) {
            _aligned_free(aligned);
            continue;
        }
        Blob blob{start, size, std::unique_ptr<uint8_t, AlignedFree>(aligned), tracks};
        result.push_back(std::move(blob));
        magic = start + size - 1;
    }
    return result;
}

uint32_t component_count(acl::track_type8 type) {
    switch (type) {
    case acl::track_type8::float1f: return 1;
    case acl::track_type8::float2f: return 2;
    case acl::track_type8::float3f: return 3;
    case acl::track_type8::float4f:
    case acl::track_type8::vector4f: return 4;
    case acl::track_type8::qvvf: return 10;
    default: return 0;
    }
}

void write_u32(std::ofstream& output, uint32_t value) {
    output.write(reinterpret_cast<const char*>(&value), sizeof(value));
}

void write_f32(std::ofstream& output, float value) {
    output.write(reinterpret_cast<const char*>(&value), sizeof(value));
}

// Locate the compressed_database and its two stripped bulk-data blocks.
// The blocks are verified against the hashes stored in the database header, so a
// wrong guess is rejected rather than crashing inside decompression.
struct Database {
    std::unique_ptr<uint8_t, AlignedFree> bytes;
    const acl::compressed_database* db = nullptr;
    std::unique_ptr<uint8_t, AlignedFree> medium;
    std::unique_ptr<uint8_t, AlignedFree> low;
    uint32_t medium_size = 0;
    uint32_t low_size = 0;
    bool ok = false;
};

// The bulk blocks are appended to the end of the .manis by cobra-tools, each
// padded to an alignment boundary. Search backwards from a known end point so we
// test a handful of offsets rather than the whole file.
bool find_bulk_before(const std::vector<uint8_t>& file, uint32_t size, uint32_t want_hash,
                      size_t search_end, size_t& found) {
    constexpr size_t k_max_padding = 256;
    if (size > search_end || search_end > file.size()) return false;
    for (size_t pad = 0; pad <= k_max_padding; ++pad) {
        if (size_t(size) + pad > search_end) break;
        const size_t off = search_end - pad - size;
        if (acl::hash32(file.data() + off, size) == want_hash) { found = off; return true; }
    }
    return false;
}

Database load_database(const std::vector<uint8_t>& file) {
    Database out;
    for (size_t magic = 8; magic + 4 <= file.size(); ++magic) {
        if (read_u32(file.data() + magic) != k_db_tag) continue;
        const size_t start = magic - 8;
        const uint32_t size = read_u32(file.data() + start);
        if (size < 32 || start + size > file.size()) continue;
        auto* aligned = static_cast<uint8_t*>(_aligned_malloc(size, 16));
        std::memcpy(aligned, file.data() + start, size);
        out.bytes.reset(aligned);
        out.db = reinterpret_cast<const acl::compressed_database*>(aligned);
        if (out.db->is_valid(true).any()) { out.db = nullptr; out.bytes.reset(); continue; }
        break;
    }
    if (out.db == nullptr) return out;

    out.medium_size = out.db->get_bulk_data_size(acl::quality_tier::medium_importance);
    out.low_size = out.db->get_bulk_data_size(acl::quality_tier::lowest_importance);
    if (out.medium_size == 0 && out.low_size == 0) return out;

    // hashes live in the database header after bulk_data_size[2] and bulk_data_offset[2]
    const uint8_t* h = out.bytes.get();
    uint32_t hash_med = 0, hash_low = 0;
    const uint32_t db_size = read_u32(h);
    for (size_t i = 0; i + 24 <= db_size; i += 4) {
        if (read_u32(h + i) == out.medium_size && read_u32(h + i + 4) == out.low_size) {
            hash_med = read_u32(h + i + 16);
            hash_low = read_u32(h + i + 20);
            break;
        }
    }
    if (hash_med == 0 && hash_low == 0) return out;

    // observed layout: [ ... clips ... ][ low tier block ][ medium tier block ]EOF
    size_t med_off = 0, low_off = 0;
    if (!find_bulk_before(file, out.medium_size, hash_med, file.size(), med_off)) return out;
    if (!find_bulk_before(file, out.low_size, hash_low, med_off, low_off)) return out;

    auto* mp = static_cast<uint8_t*>(_aligned_malloc(out.medium_size, 16));
    std::memcpy(mp, file.data() + med_off, out.medium_size);
    out.medium.reset(mp);
    auto* lp = static_cast<uint8_t*>(_aligned_malloc(out.low_size, 16));
    std::memcpy(lp, file.data() + low_off, out.low_size);
    out.low.reset(lp);
    out.ok = true;
    std::cout << "database bulk found: medium @" << med_off << " (" << out.medium_size
              << "), low @" << low_off << " (" << out.low_size << ")\n";
    return out;
}

void decode_blob(const Blob& blob, const std::string& output_path,
                 acl::database_context<DbSettings>* dbctx) {
    const auto& tracks = *blob.tracks;
    const auto type = tracks.get_track_type();
    const uint32_t num_tracks = tracks.get_num_tracks();
    const uint32_t num_samples = tracks.get_num_samples_per_track();
    const uint32_t num_components = component_count(type);
    if (num_components == 0)
        throw std::runtime_error("unsupported ACL track type");

    acl::ansi_allocator allocator;
    acl::acl_impl::debug_track_writer writer(allocator, type, num_tracks);
    acl::decompression_context<TrackSettings> context;
    const bool init_ok = (dbctx != nullptr && tracks.has_database())
        ? context.initialize(tracks, *dbctx)
        : context.initialize(tracks);
    if (!init_ok)
        throw std::runtime_error("ACL context initialization failed");

    std::ofstream output(output_path, std::ios::binary);
    if (!output)
        throw std::runtime_error("could not open output file");
    output.write("JACL", 4);
    write_u32(output, 1);
    write_u32(output, static_cast<uint32_t>(type));
    write_u32(output, num_tracks);
    write_u32(output, num_samples);
    write_u32(output, num_components);
    write_f32(output, tracks.get_sample_rate());

    for (uint32_t sample = 0; sample < num_samples; ++sample) {
        if (type == acl::track_type8::qvvf) {
            const float default_marker = std::numeric_limits<float>::quiet_NaN();
            for (uint32_t track = 0; track < num_tracks; ++track) {
                auto& qvv = writer.tracks_typed.qvvf[track];
                qvv.rotation = rtm::quat_set(default_marker, default_marker, default_marker, default_marker);
                qvv.translation = rtm::vector_set(default_marker);
                qvv.scale = rtm::vector_set(default_marker);
            }
        } else {
            std::memset(writer.tracks_typed.any, 0, writer.buffer_size);
        }

        const float time = std::min(
            static_cast<float>(sample) / tracks.get_sample_rate(),
            tracks.get_finite_duration());
        context.seek(time, acl::sample_rounding_policy::none);
        context.decompress_tracks(writer);

        for (uint32_t track = 0; track < num_tracks; ++track) {
            if (type == acl::track_type8::qvvf) {
                const auto qvv = writer.read_qvv(track);
                float values[10];
                rtm::quat_store(qvv.rotation, values);
                rtm::vector_store3(qvv.translation, values + 4);
                rtm::vector_store3(qvv.scale, values + 7);
                output.write(reinterpret_cast<const char*>(values), sizeof(values));
            } else if (type == acl::track_type8::float1f) {
                write_f32(output, writer.read_float1(track));
            } else {
                const auto value =
                    type == acl::track_type8::float2f ? writer.read_float2(track) :
                    type == acl::track_type8::float3f ? writer.read_float3(track) :
                    type == acl::track_type8::float4f ? writer.read_float4(track) :
                                                        writer.read_vector4(track);
                float values[4];
                rtm::vector_store(value, values);
                output.write(
                    reinterpret_cast<const char*>(values),
                    sizeof(float) * num_components);
            }
        }
    }
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc < 2 || argc > 3) {
            std::cerr << "usage: jwe3_acl_decode <input.manis> [output-prefix]\n";
            return 2;
        }
        const auto file = read_file(argv[1]);
        const auto blobs = find_blobs(file);
        std::cout << "acl_blob_count=" << blobs.size() << '\n';

        // Bind the ACL database if this file has one; without it, clips decode
        // from coarse retained frames only and animations import far too stiff.
        acl::ansi_allocator db_allocator;
        Database database = load_database(file);
        std::unique_ptr<acl::debug_database_streamer> med_streamer, low_streamer;
        std::unique_ptr<acl::database_context<DbSettings>> db_context;
        if (database.ok) {
            med_streamer = std::make_unique<acl::debug_database_streamer>(
                db_allocator, database.medium.get(), database.medium_size);
            low_streamer = std::make_unique<acl::debug_database_streamer>(
                db_allocator, database.low.get(), database.low_size);
            db_context = std::make_unique<acl::database_context<DbSettings>>();
            if (db_context->initialize(db_allocator, *database.db, *med_streamer, *low_streamer)) {
                db_context->stream_in(acl::quality_tier::medium_importance);
                db_context->stream_in(acl::quality_tier::lowest_importance);
                std::cout << "database_bound=1\n";
            } else {
                db_context.reset();
                std::cout << "database_bound=0 (context init failed)\n";
            }
        } else {
            std::cout << "database_bound=0"
                      << (database.db ? " (bulk data not located)" : " (no database)") << '\n';
        }
        for (size_t index = 0; index < blobs.size(); ++index) {
            const auto& blob = blobs[index];
            const auto& tracks = *blob.tracks;
            std::cout << "[" << index << "] offset=" << blob.file_offset
                      << " size=" << blob.size
                      << " version=" << static_cast<uint32_t>(tracks.get_version())
                      << " type=" << static_cast<uint32_t>(tracks.get_track_type())
                      << " tracks=" << tracks.get_num_tracks()
                      << " samples=" << tracks.get_num_samples_per_track()
                      << " sample_rate=" << std::setprecision(8) << tracks.get_sample_rate()
                      << '\n';
            if (argc == 3) {
                const std::string output = std::string(argv[2]) + "." +
                    std::to_string(index) + ".jacl";
                decode_blob(blob, output, db_context.get());
                std::cout << "  wrote=" << output << '\n';
            }
        }
        return blobs.empty() ? 1 : 0;
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << '\n';
        return 1;
    }
}

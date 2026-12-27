using Chimera.Core.Models;
using Chimera.Core.Parts;

namespace Chimera.Core.Library;

/// <summary>An imported dinosaur, ready to be used as a body or to give parts.</summary>
public sealed record Dinosaur(string ModelId, IReadOnlyList<Piece> Pieces, Skeleton Skeleton)
{
    public BodyPlan Plan { get; } = new(ModelId, Skeleton);
}

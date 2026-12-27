// How the 3D view colours the hybrid.
//
// Skin has one picture for its colour and one for its relief. A feather has two pictures as well, but each with places of its own: the
// dinosaur's colours at c, and the cards at t. The cards are pictures of single feathers; their shades go over the colour, and their opacity
// cuts the feather out.
//
// The names and the order of everything up to "Colouring" belong to Helix Toolkit, whose own shader this one replaces.

#pragma pack_matrix(row_major)

struct Light
{
    int iLightType;
    float3 paddingL;
    float4 vLightDir;               // towards the light
    float4 vLightPos, vLightAtt, vLightSpot, vLightColor;
    float4x4 mLightView, mLightProj;
};

cbuffer cbMesh : register(b1)
{
    float4x4 mWorld;
    bool bInvertNormal, bHasInstances, bHasInstanceParams, bHasBones;
    float4 vParams, vColor, wireframeColor;
    bool3 bParams;
    bool bBatched;
    float minTessDistance, maxTessDistance, minTessFactor, maxTessFactor;
    float4 vMaterialDiffuse, vMaterialAmbient, vMaterialEmissive, vMaterialSpecular, vMaterialReflect;
    bool bHasDiffuseMap, bHasNormalMap, bHasCubeMap, bRenderShadowMap;
    bool bHasEmissiveMap, bHasAlphaMap, bHasSpecularMap, bAutoTengent;
    bool bHasDisplacementMap, bRenderPBR, bRenderFlat;
    float sMaterialShininess;
    float4 displacementMapScaleMask, uvTransformR1, uvTransformR2;
    float vertColorBlending;
    float3 padding4;
};

cbuffer cbLights : register(b3)
{
    Light Lights[8];
    float4 vLightAmbient;
    int NumLights;
    bool bHasEnvironmentMap;
    int NumEnvironmentMapMipLevels;
    float padding;
};

Texture2D texDiffuseMap : register(t0);
Texture2D<float3> texNormalMap : register(t1);
Texture2D texAlphaMap : register(t2);
SamplerState samplerSurface : register(s0);

struct Point
{
    float4 p : SV_POSITION;
    float4 vEye : POSITION0;
    float3 n : NORMAL;
    float4 wp : POSITION1;
    float4 sp : TEXCOORD1;
    float2 t : TEXCOORD0;
    float3 t1 : TANGENT;
    float3 t2 : BINORMAL;
    float4 c : COLOR;
    float4 c2 : COLOR1;
    float4 cDiffuse : COLOR2;
};

// ---- Colouring ----

static const float SAMPLES = 4;     // as many as BodyView asks for

float3 Relief(Point at)
{
    float3 normal = normalize(at.n);
    if (!bHasNormalMap) return normal;
    float3 bump = texNormalMap.Sample(samplerSurface, at.t) * 2 - 1;
    return normalize(normal + bump.x * normalize(at.t1) + bump.y * normalize(at.t2));
}

// The game mixes the two as light, not as the numbers in a picture.
float3 Shaded(float3 colour, float3 shade)
{
    colour = pow(max(colour, 0), 2.2);
    shade = pow(max(shade, 0), 2.2);
    return pow(saturate(colour < 0.5 ? 2 * colour * shade : 1 - 2 * (1 - colour) * (1 - shade)), 1 / 2.2);
}

float4 main(Point at, out uint covered : SV_Coverage) : SV_Target
{
    covered = 0xFFFFFFFF;
    float3 colour = at.cDiffuse.rgb;
    if (bHasAlphaMap)
    {
        float4 card = texAlphaMap.Sample(samplerSurface, at.t);
        uint parts = (uint) round(card.a * SAMPLES);
        if (parts == 0) discard;
        covered = (1u << parts) - 1;            // a soft edge without having to draw the feathers in order
        colour = Shaded(bHasDiffuseMap ? colour * texDiffuseMap.Sample(samplerSurface, at.c.xy).rgb : colour, card.rgb);
    }
    else if (bHasDiffuseMap)
        colour *= texDiffuseMap.Sample(samplerSurface, at.t).rgb;

    float3 normal = Relief(at), eye = normalize(at.vEye.xyz), light = 0;
    for (int i = 0; i < NumLights; i++)
    {
        float3 towards = normalize(Lights[i].vLightDir.xyz);
        float4 how = lit(dot(normal, towards), dot(normal, normalize(eye + towards)), sMaterialShininess);
        light += (how.y * colour + how.z * vMaterialSpecular.rgb) * Lights[i].vLightColor.rgb;
    }
    return float4(saturate(light), 1);
}

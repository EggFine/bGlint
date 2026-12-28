#include "bglint.hlsli"
Texture2DArray<float4> maps : register(t0);
SamplerState filterState : register(s1);
Texture2D<float4> mono : register(t2);
float main(float2 uv : TEXCOORD0) : SV_Target0 {
    float3 v = float3(0,0,1), l = normalize(float3(.2,0,1));
    return glintSpecular(maps, filterState, uv, v, l)
         + glintSpecularLod(maps, filterState, uv, v, l, 1.25)
         + glintEllipse(maps, filterState, uv, v, l) + glintEllipseLod(maps, filterState, uv, v, l, 1.2)
         + glintSingle(mono, filterState, uv, v, l)
         + glintDirectional(mono, filterState, uv, v, l)
         + glintRadial(mono, filterState, uv, v, l)
         + glintRadialLod(mono, filterState, uv, v, l, 2.3)
         + glintDirectionalLod(mono, filterState, uv, v, l, 2.3)
         + glintSingleLod(mono, filterState, uv, v, l, 2.3)
         + glintRadialPair(mono, mono, filterState, uv, v, l)
         + glintRadialPairLod(mono, mono, filterState, uv, v, l, 1.5)
         + glintDirectionalPair(mono, mono, filterState, uv, v, l)
         + glintDirectionalPairLod(mono, mono, filterState, uv, v, l, 1.5)
         + glintPair(mono, mono, filterState, uv, v, l) + glintPairLod(mono, mono, filterState, uv, v, l, 2.3);
}

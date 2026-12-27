#include "glintbake.hlsli"
Texture2DArray<float4> maps : register(t0);
SamplerState filterState : register(s1);
float main(float2 uv : TEXCOORD0) : SV_Target0 {
    return glintSpecular(maps, filterState, uv, float3(0,0,1), normalize(float3(.2,0,1)));
}

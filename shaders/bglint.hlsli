#ifndef BGLINT_HLSLI
#define BGLINT_HLSLI

// Linear RGBA8, trilinear repeat. Keep all baked levels and disable sRGB.
// Supply unit tangent-space vectors pointing towards the viewer and light.
// Results include N.L with unit Fresnel. Apply F and intensity externally.
float3 glintNormal(float2 packedXY) {
    float2 xy = packedXY * 2.0 - 1.0;
    return normalize(float3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))));
}

float glintGGX(float3 n, float roughness, float3 v, float3 l, float3 h) {
    float nv = dot(n, v), nl = dot(n, l), nh = min(1.0, dot(n, h));
    if (nv <= 0.0 || nl <= 0.0 || nh <= 0.0) return 0.0;
    float r = max(0.075, roughness);
    float a2 = r*r*r*r;
    // Near a narrow peak, 1 - dot(n,h)^2 loses most of its precision.
    // The squared cross product gives sin^2 directly for unit vectors.
    float3 axis = cross(n, h);
    float d = dot(axis, axis) + nh*nh*a2;
    float g = nl * sqrt(nv*nv*(1.0 - a2) + a2)
            + nv * sqrt(nl*nl*(1.0 - a2) + a2);
    return 0.5 * nl * a2 / (3.14159265359 * d*d * g);
}

float glintLobe(float4 data, float3 v, float3 l, float3 h) {
    return data.a * glintGGX(glintNormal(data.rg), data.b, v, l, h);
}

float glintEvaluateSingle(float4 data, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(normalize(data.rgb * 2.0 - 1.0), data.a, v, l, normalize(v+l));
}

float glintEvaluateDual(float4 a, float4 b, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    float3 h = normalize(v+l);
    return glintLobe(a, v, l, h) + glintLobe(b, v, l, h);
}

// Directional RGBA8 only. The 30 to 45 degree transition is in N.H,
// after texture filtering. Fetch once, then evaluate for each direct light.
float glintDirectionalRoughness(float4 data, float3 n, float3 h) {
    float t = smoothstep(0.7071067812, 0.8660254038, dot(n,h));
    return lerp(data.b, data.a, t);
}
float glintEvaluateDirectional(float4 data, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    float3 h = normalize(v+l);
    float3 n = glintNormal(data.rg);
    return glintGGX(n, glintDirectionalRoughness(data,n,h), v, l, h);
}
float glintDirectional(Texture2D<float4> material, SamplerState s, float2 uv, float3 v, float3 l) {
    return glintEvaluateDirectional(material.Sample(s, uv), v, l);
}
float glintDirectionalLod(Texture2D<float4> material, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateDirectional(material.SampleLevel(s, uv, lod), v, l);
}

// Radial RGBA8. Filter *before* extracting the normal length.
// Match the tail only when the view and light are close together.
float glintRadialRoughness(float4 data, float3 n, float3 h, float vl) {
    float offPeak = 1.0 - smoothstep(0.7071067812, 0.8660254038, dot(n,h));
    float confidence = smoothstep(0.5, 0.8660254038, vl);
    float loss = clamp(1.0 - length(data.rgb*2.0-1.0), 0.0, 0.22);
    return data.a - min(data.a, 0.85*loss) * offPeak * confidence;
}
float3 glintRadialNormal(float4 data) {
    float3 n = data.rgb*2.0-1.0;
    return dot(n,n) < 1e-12 ? float3(0.0,0.0,1.0) : normalize(n);
}
float glintEvaluateRadial(float4 data, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    float3 h = normalize(v+l);
    float3 n = glintRadialNormal(data);
    return glintGGX(n,glintRadialRoughness(data,n,h,dot(v,l)),v,l,h);
}
float glintRadial(Texture2D<float4> material, SamplerState s, float2 uv, float3 v, float3 l) {
    return glintEvaluateRadial(material.Sample(s, uv), v, l);
}
float glintRadialLod(Texture2D<float4> material, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateRadial(material.SampleLevel(s, uv, lod), v, l);
}

// Angular BC5 + BC7: the second sampler returns Z and W in RG.
float glintRadialPair(Texture2D<float4> xy, Texture2D<float4> zw, SamplerState s, float2 uv, float3 v, float3 l) {
    return glintEvaluateRadial(float4(xy.Sample(s, uv).rg, zw.Sample(s, uv).rg), v, l);
}
float glintRadialPairLod(Texture2D<float4> xy, Texture2D<float4> zw, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateRadial(float4(xy.SampleLevel(s, uv, lod).rg, zw.SampleLevel(s, uv, lod).rg), v, l);
}
float glintDirectionalPair(Texture2D<float4> xy, Texture2D<float4> zw, SamplerState s, float2 uv, float3 v, float3 l) {
    return glintEvaluateDirectional(float4(xy.Sample(s, uv).rg, zw.Sample(s, uv).rg), v, l);
}
float glintDirectionalPairLod(Texture2D<float4> xy, Texture2D<float4> zw, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateDirectional(float4(xy.SampleLevel(s, uv, lod).rg, zw.SampleLevel(s, uv, lod).rg), v, l);
}

// One linear RGBA8 or BC7 texture.
float glintSingle(Texture2D<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l) {
    return glintEvaluateSingle(material.Sample(filterState, uv), v, l);
}
float glintSingleLod(Texture2D<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateSingle(material.SampleLevel(filterState, uv, lod), v, l);
}

// A matched BC5 normal and BC7 roughness pair. Filter before reconstructing Z.
float glintPair(Texture2D<float4> normals, Texture2D<float4> roughness, SamplerState s, float2 uv, float3 v, float3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(normals.Sample(s, uv).rg), roughness.Sample(s, uv).g, v, l, normalize(v+l));
}
float glintPairLod(Texture2D<float4> normals, Texture2D<float4> roughness, SamplerState s, float2 uv, float3 v, float3 l, float lod) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(normals.SampleLevel(s, uv, lod).rg), roughness.SampleLevel(s, uv, lod).g, v, l, normalize(v+l));
}

// Two RGBA8 array layers from dual.
float glintSpecular(Texture2DArray<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l) {
    float4 a = material.Sample(filterState, float3(uv, 0.0));
    float4 b = material.Sample(filterState, float3(uv, 1.0));
    return glintEvaluateDual(a, b, v, l);
}
float glintSpecularLod(Texture2DArray<float4> material, SamplerState filterState,
                    float2 uv, float3 v, float3 l, float lod) {
    float4 a = material.SampleLevel(filterState, float3(uv, 0.0), lod);
    float4 b = material.SampleLevel(filterState, float3(uv, 1.0), lod);
    return glintEvaluateDual(a, b, v, l);
}

// Layer 1 stores a double-angle vector so interpolation across the axis wrap is continuous.
float glintEvaluateEllipse(float4 m, float2 q, float3 v, float3 l) {
    float3 n = normalize(2.0*m.xyz-1.0);
    float nv=dot(n,v), nl=dot(n,l);
    if(nv<=0.0 || nl<=0.0) return 0.0;
    float3 h=normalize(v+l);
    float2 e=(q*255.0-128.0)/127.0;
    float strength=min(1.0,length(e));
    float angle=strength>0.000001 ? 0.5*atan2(e.y,e.x) : 0.0;
    float k=1.0/(1.0+n.z);
    float3 t0=float3(1.0-n.x*n.x*k,-n.x*n.y*k,-n.x);
    float3 b0=float3(-n.x*n.y*k,1.0-n.y*n.y*k,-n.y);
    float3 t=t0*cos(angle)+b0*sin(angle), b=b0*cos(angle)-t0*sin(angle);
    float alpha=max(0.075*0.075,m.a*m.a), ratio=exp(1.09861228867*strength);
    float ax=min(1.0,alpha*ratio), ay=max(0.075*0.075,alpha/ratio);
    float3 d=float3(dot(h,t)/ax,dot(h,b)/ay,dot(h,n));
    float gv=length(float3(dot(v,t)*ax,dot(v,b)*ay,nv));
    float gl=length(float3(dot(l,t)*ax,dot(l,b)*ay,nl));
    return 0.5*nl/(3.14159265359*ax*ay*dot(d,d)*dot(d,d)*(nl*gv+nv*gl));
}
float glintEllipse(Texture2DArray<float4> m, SamplerState filterState, float2 uv, float3 v, float3 l) {
    return glintEvaluateEllipse(m.Sample(filterState, float3(uv,0.0)), m.Sample(filterState, float3(uv,1.0)).rg, v, l);
}
float glintEllipseLod(Texture2DArray<float4> m, SamplerState filterState, float2 uv, float3 v, float3 l, float lod) {
    return glintEvaluateEllipse(m.SampleLevel(filterState, float3(uv,0.0), lod), m.SampleLevel(filterState, float3(uv,1.0), lod).rg, v, l);
}

// Bounded line filter. Use clamp, bilinear filtering and hardware anisotropy 1.
// axis is in texel space. Match taps to the atlas build and last to max_lod.
float4 glintAtlasLine(Texture2D<float4> m, SamplerState s, float2 uv, float2 axis, int lod, int taps) {
    uint w,h,levels; m.GetDimensions(lod,w,h,levels);
    float2 size = float2(w,h);
    float4 sum = 0.0;
    for (int i=0; i<taps; ++i) {
        float2 delta = axis*(float(i)-0.5*float(taps-1))/size;
        sum += m.SampleLevel(s,uv+delta,float(lod));
    }
    return sum/float(taps);
}
float4 glintAtlasLod(Texture2D<float4> m, SamplerState s, float2 uv, float2 axis, float lod, int last, int taps) {
    float2 d = dot(axis,axis)>1e-12 ? normalize(axis) : float2(1.0,0.0);
    float level = clamp(lod,0.0,float(last));
    int lo = int(level);
    int n = clamp(taps,1,16);
    float4 a = glintAtlasLine(m,s,uv,d,lo,n);
    if (lo==last || level==float(lo)) return a;
    float4 b = glintAtlasLine(m,s,uv,d,lo+1,n);
    return lerp(a,b,level-float(lo));
}
#endif

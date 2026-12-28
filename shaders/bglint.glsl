#ifndef BGLINT_GLSL
#define BGLINT_GLSL

// Linear RGBA8, trilinear repeat. Keep all baked levels and disable sRGB.
// Supply unit tangent-space vectors pointing towards the viewer and light.
// Results include N.L with unit Fresnel. Apply F and intensity externally.
vec3 glintNormal(vec2 packedXY) {
    vec2 xy = packedXY * 2.0 - 1.0;
    return normalize(vec3(xy, sqrt(max(0.0, 1.0 - dot(xy, xy)))));
}

float glintGGX(vec3 n, float roughness, vec3 v, vec3 l, vec3 h) {
    float nv = dot(n, v), nl = dot(n, l), nh = min(1.0, dot(n, h));
    if (nv <= 0.0 || nl <= 0.0 || nh <= 0.0) return 0.0;
    float r = max(0.075, roughness);
    float a2 = r*r*r*r;
    // Near a narrow peak, 1 - dot(n,h)^2 loses most of its precision.
    // The squared cross product gives sin^2 directly for unit vectors.
    vec3 axis = cross(n, h);
    float d = dot(axis, axis) + nh*nh*a2;
    float g = nl * sqrt(nv*nv*(1.0 - a2) + a2)
            + nv * sqrt(nl*nl*(1.0 - a2) + a2);
    return 0.5 * nl * a2 / (3.14159265359 * d*d * g);
}

float glintLobe(vec4 data, vec3 v, vec3 l, vec3 h) {
    return data.a * glintGGX(glintNormal(data.rg), data.b, v, l, h);
}

float glintEvaluateSingle(vec4 data, vec3 v, vec3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(normalize(data.rgb * 2.0 - 1.0), data.a, v, l, normalize(v+l));
}

float glintEvaluateDual(vec4 a, vec4 b, vec3 v, vec3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    vec3 h = normalize(v+l);
    return glintLobe(a, v, l, h) + glintLobe(b, v, l, h);
}

// Directional RGBA8 only. The 30 to 45 degree transition is in N.H,
// after texture filtering. Fetch once, then evaluate for each direct light.
float glintDirectionalRoughness(vec4 data, vec3 n, vec3 h) {
    float t = smoothstep(0.7071067812, 0.8660254038, dot(n,h));
    return mix(data.b, data.a, t);
}
float glintEvaluateDirectional(vec4 data, vec3 v, vec3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    vec3 h = normalize(v+l);
    vec3 n = glintNormal(data.rg);
    return glintGGX(n, glintDirectionalRoughness(data,n,h), v, l, h);
}
float glintDirectional(sampler2D material, vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateDirectional(texture(material, uv), v, l);
}
float glintDirectionalLod(sampler2D material, vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateDirectional(textureLod(material, uv, lod), v, l);
}

// Radial RGBA8. Filter *before* extracting the normal length.
// Match the tail only when the view and light are close together.
float glintRadialRoughness(vec4 data, vec3 n, vec3 h, float vl) {
    float offPeak = 1.0 - smoothstep(0.7071067812, 0.8660254038, dot(n,h));
    float confidence = smoothstep(0.5, 0.8660254038, vl);
    float loss = clamp(1.0 - length(data.rgb*2.0-1.0), 0.0, 0.22);
    return data.a - min(data.a, 0.85*loss) * offPeak * confidence;
}
vec3 glintRadialNormal(vec4 data) {
    vec3 n = data.rgb*2.0-1.0;
    return dot(n,n) < 1e-12 ? vec3(0.0,0.0,1.0) : normalize(n);
}
float glintEvaluateRadial(vec4 data, vec3 v, vec3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    vec3 h = normalize(v+l);
    vec3 n = glintRadialNormal(data);
    return glintGGX(n,glintRadialRoughness(data,n,h,dot(v,l)),v,l,h);
}
float glintRadial(sampler2D material, vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateRadial(texture(material, uv), v, l);
}
float glintRadialLod(sampler2D material, vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateRadial(textureLod(material, uv, lod), v, l);
}

// Angular BC5 + BC7: the second sampler returns Z and W in RG.
float glintRadialPair(sampler2D xy, sampler2D zw, vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateRadial(vec4(texture(xy, uv).rg, texture(zw, uv).rg), v, l);
}
float glintRadialPairLod(sampler2D xy, sampler2D zw, vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateRadial(vec4(textureLod(xy, uv, lod).rg, textureLod(zw, uv, lod).rg), v, l);
}
float glintDirectionalPair(sampler2D xy, sampler2D zw, vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateDirectional(vec4(texture(xy, uv).rg, texture(zw, uv).rg), v, l);
}
float glintDirectionalPairLod(sampler2D xy, sampler2D zw, vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateDirectional(vec4(textureLod(xy, uv, lod).rg, textureLod(zw, uv, lod).rg), v, l);
}

// One linear RGBA8 or BC7 texture.
float glintSingle(sampler2D material,
                    vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateSingle(texture(material, uv), v, l);
}
float glintSingleLod(sampler2D material,
                    vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateSingle(textureLod(material, uv, lod), v, l);
}

// A matched BC5 normal and BC7 roughness pair. Filter before reconstructing Z.
float glintPair(sampler2D normals, sampler2D roughness, vec2 uv, vec3 v, vec3 l) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(texture(normals, uv).rg), texture(roughness, uv).g, v, l, normalize(v+l));
}
float glintPairLod(sampler2D normals, sampler2D roughness, vec2 uv, vec3 v, vec3 l, float lod) {
    if (dot(v+l,v+l) < 1e-12) return 0.0;
    return glintGGX(glintNormal(textureLod(normals, uv, lod).rg), textureLod(roughness, uv, lod).g, v, l, normalize(v+l));
}

// Two RGBA8 array layers from dual.
float glintSpecular(sampler2DArray material,
                    vec2 uv, vec3 v, vec3 l) {
    vec4 a = texture(material, vec3(uv, 0.0));
    vec4 b = texture(material, vec3(uv, 1.0));
    return glintEvaluateDual(a, b, v, l);
}
float glintSpecularLod(sampler2DArray material,
                    vec2 uv, vec3 v, vec3 l, float lod) {
    vec4 a = textureLod(material, vec3(uv, 0.0), lod);
    vec4 b = textureLod(material, vec3(uv, 1.0), lod);
    return glintEvaluateDual(a, b, v, l);
}

// Layer 1 stores a double-angle vector so interpolation across the axis wrap is continuous.
float glintEvaluateEllipse(vec4 m, vec2 q, vec3 v, vec3 l) {
    vec3 n = normalize(2.0*m.xyz-1.0);
    float nv=dot(n,v), nl=dot(n,l);
    if(nv<=0.0 || nl<=0.0) return 0.0;
    vec3 h=normalize(v+l);
    vec2 e=(q*255.0-128.0)/127.0;
    float strength=min(1.0,length(e));
    float angle=strength>0.000001 ? 0.5*atan(e.y,e.x) : 0.0;
    float k=1.0/(1.0+n.z);
    vec3 t0=vec3(1.0-n.x*n.x*k,-n.x*n.y*k,-n.x);
    vec3 b0=vec3(-n.x*n.y*k,1.0-n.y*n.y*k,-n.y);
    vec3 t=t0*cos(angle)+b0*sin(angle), b=b0*cos(angle)-t0*sin(angle);
    float alpha=max(0.075*0.075,m.a*m.a), ratio=exp(1.09861228867*strength);
    float ax=min(1.0,alpha*ratio), ay=max(0.075*0.075,alpha/ratio);
    vec3 d=vec3(dot(h,t)/ax,dot(h,b)/ay,dot(h,n));
    float gv=length(vec3(dot(v,t)*ax,dot(v,b)*ay,nv));
    float gl=length(vec3(dot(l,t)*ax,dot(l,b)*ay,nl));
    return 0.5*nl/(3.14159265359*ax*ay*dot(d,d)*dot(d,d)*(nl*gv+nv*gl));
}
float glintEllipse(sampler2DArray m, vec2 uv, vec3 v, vec3 l) {
    return glintEvaluateEllipse(texture(m, vec3(uv,0.0)), texture(m, vec3(uv,1.0)).rg, v, l);
}
float glintEllipseLod(sampler2DArray m, vec2 uv, vec3 v, vec3 l, float lod) {
    return glintEvaluateEllipse(textureLod(m, vec3(uv,0.0), lod), textureLod(m, vec3(uv,1.0), lod).rg, v, l);
}

// Bounded line filter. Use clamp, bilinear filtering and hardware anisotropy 1.
// axis is in texel space. Match taps to the atlas build and last to max_lod.
vec4 glintAtlasLine(sampler2D m, vec2 uv, vec2 axis, int lod, int taps) {
    vec2 size = vec2(textureSize(m, lod));
    vec4 sum = vec4(0.0);
    for (int i=0; i<taps; ++i) {
        vec2 delta = axis*(float(i)-0.5*float(taps-1))/size;
        sum += textureLod(m,uv+delta,float(lod));
    }
    return sum/float(taps);
}
vec4 glintAtlasLod(sampler2D m, vec2 uv, vec2 axis, float lod, int last, int taps) {
    vec2 d = dot(axis,axis)>1e-12 ? normalize(axis) : vec2(1.0,0.0);
    float level = clamp(lod,0.0,float(last));
    int lo = int(level);
    int n = clamp(taps,1,16);
    vec4 a = glintAtlasLine(m,uv,d,lo,n);
    if (lo==last || level==float(lo)) return a;
    vec4 b = glintAtlasLine(m,uv,d,lo+1,n);
    return mix(a,b,level-float(lo));
}
#endif

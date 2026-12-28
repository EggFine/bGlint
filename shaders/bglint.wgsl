// bGlint 2.0. Linear material layer plus the RG double-angle layer.
// Pass unit view and light vectors in the same tangent space.
fn glintEvaluateEllipse(m:vec4f, q:vec2f, v:vec3f, l:vec3f) -> f32 {
    let n = normalize(2.0*m.xyz - 1.0);
    let nv = dot(n,v);
    let nl = dot(n,l);
    if nv <= 0.0 || nl <= 0.0 { return 0.0; }
    let h = normalize(v+l);
    let e = (q*255.0 - 128.0) / 127.0;
    let strength = min(1.0,length(e));
    var angle = 0.0;
    if strength > 0.000001 { angle = 0.5*atan2(e.y,e.x); }
    let k = 1.0 / (1.0+n.z);
    let t0 = vec3f(1.0-n.x*n.x*k, -n.x*n.y*k, -n.x);
    let b0 = vec3f(-n.x*n.y*k, 1.0-n.y*n.y*k, -n.y);
    let t = t0*cos(angle)+b0*sin(angle);
    let b = b0*cos(angle)-t0*sin(angle);
    let alpha = max(0.075*0.075,m.a*m.a);
    let ratio = exp(1.09861228867*strength);
    let ax = min(1.0,alpha*ratio);
    let ay = max(0.075*0.075,alpha/ratio);
    let d = vec3f(dot(h,t)/ax,dot(h,b)/ay,dot(h,n));
    let gv = length(vec3f(dot(v,t)*ax,dot(v,b)*ay,nv));
    let gl = length(vec3f(dot(l,t)*ax,dot(l,b)*ay,nl));
    return 0.5*nl/(3.14159265359*ax*ay*dot(d,d)*dot(d,d)*(nl*gv+nv*gl));
}

fn glintEllipseLod(m:texture_2d_array<f32>, s:sampler, uv:vec2f, v:vec3f, l:vec3f, lod:f32) -> f32 {
    return glintEvaluateEllipse(textureSampleLevel(m,s,uv,0,lod),
        textureSampleLevel(m,s,uv,1,lod).rg,v,l);
}

// Unnormalized means are propagated between levels. Use the normalized result
// only for the final texture. Input XYZ normals must be signed and unit length.
fn glintFromMean(avg:vec4f, vmf:bool) -> vec4f {
    var n = vec3f(0,0,1);
    let rho = min(1.0,length(avg.xyz));
    if rho > 1e-9 { n = normalize(avg.xyz); }
    var r = avg.w;
    if vmf && rho < 1.0-1e-7 {
        var inv = 1.0;
        if rho > 0.0 { inv = (1.0-rho*rho)/(rho*(3.0-rho*rho)); }
        r = min(1.0,sqrt(sqrt(r*r*r*r+min(.5*inv,.04))));
    }
    return vec4f(n,r);
}

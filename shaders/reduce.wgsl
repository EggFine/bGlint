// Concatenate after shaders/bglint.wgsl. For a power-of-two input, use
// dispatchWorkgroups(ceil(outputWidth/8), ceil(outputHeight/8)).
struct Grid { width:u32, height:u32, vmf:u32 }
@group(0) @binding(0) var<storage,read> source:array<vec4f>;
@group(0) @binding(1) var<storage,read_write> means:array<vec4f>;
@group(0) @binding(2) var<storage,read_write> outputTexels:array<vec4f>;
@group(0) @binding(3) var<uniform> grid:Grid;
@compute @workgroup_size(8,8)
fn glintReduce(@builtin(global_invocation_id) pos:vec3u) {
    let size = max(vec2u(grid.width,grid.height)/2u,vec2u(1));
    if any(pos.xy>=size) { return; }
    let dx = min(1u, grid.width - 1u);
    let dy = min(1u, grid.height - 1u)*grid.width;
    let i = 2u*(pos.x+pos.y*grid.width);
    let j = pos.x+pos.y*size.x;
    let mean = (source[i]+source[i+dx]+source[i+dy]+source[i+dx+dy])*.25;
    means[j] = mean;
    outputTexels[j] = glintFromMean(mean,grid.vmf!=0u);
}

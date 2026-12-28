# UV 岛与边界

```sh
build/bglint normal.png roughness.png --islands charts.png --padding 1 --json -o atlas.ktx2
build/bglint normal.png roughness.png --address clamp --method fit -o tile.ktx2
```

ID 图与输入等大。红通道为 8 或 16 位无符号整数，0 为无效区，不同 UV 岛使用不同正整数。不要抗锯齿或做色彩转换。空白区可用黑色，计算时忽略其法线。输入使用纹素中心对齐的图表，已经切开的图表若要跨缝共享内容，仍需在源端处理切线基变换。

每一级都直接按面积读取原图，排除空白和上一级扩出的边。先检查每个覆盖区域只含一个有效岛，之后逐圈复制同岛有效纹素，边角也扩展。遇到同距离同岛的多个源时按行优先选取。每层的留边半径固定，以该层纹素计。一个覆盖区混入两个岛时返回 `mixed_footprint`，两个岛的留边相交时返回 `overlapping_padding`。冲突层和更粗层均不会写入。原始层无法留出要求的间距时报告错误。源图应预留至少两倍半径的空隙。

使用线性非 sRGB 数据，设置 CLAMP_TO_EDGE，并将最大纹理层和采样器最大 LOD 设为 JSON 的 `max_lod`。不要自动补齐缺少的层级。半径 1 适用于普通双线性采样。半径 0 只检查单个烘焙区域，无法防止采样器跨岛。强各向异性或着色器偏移可能超过保护宽度，需增加留边或降低过滤范围。

SDK 入口为 `bakeAtlas`。单图夹取模式没有额外的包裹校正，存储标签指示采样器行为。两个入口支持 fit、box、vmf 和未压缩 RGBA8。保留周期采样假设的联合校正、自动选择及压缩路径会明确拒绝这些选项。

## 有界的多点过滤

`--islands charts.png --atlas-taps 8` 需要每侧至少 4 纹素。批处理使用 atlas_taps。
SDK 的 `atlasPadding(N)` 返回向上取整的 N/2，N 为 1 至 16。显式指定的 padding 可以更宽。
在每个整数级上以一个纹素为间距放置 N 个对称的双线性采样点，最大中心偏移 (N−1)/2。
加上双线性邻居所需范围，半径 ceil(N/2) 覆盖全部访问。最后混合两个相邻层级，奇数尺寸分别计算偏移。

```glsl
vec4 packedMaterial = glintAtlasLod(m, uv, majorAxisInTexels, lod, lastLevel, 8);
float response = glintEvaluateSingle(packedMaterial, viewTS, lightTS);
```

HLSL 在纹理参数之后传入 SamplerState。使用 clamp、线性过滤、硬件各向异性 1、零偏移和正确的最大级。
采样中心必须落在有效岛内部，lastLevel 取 max_lod。此边界只适用于配套函数的等距采样。
[CPU 邻域检查](../tests/atlas.cpp)对 257×129 图集的两条岛边、64 个方向、三处纵向位置以及
1、2、3、4、8、16 点设置检查了全部保留层级，共 256,512 个双线性邻居，未读到外岛或空白。

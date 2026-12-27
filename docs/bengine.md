# bEngine 可选接入

GlintBake 0.2 提供 [GlintBake::bengine](../integrations/bengine/include/glintbake/bengine.hpp) 和真实 glTF 加载器的联测。联测基于 [EggFine/bEngine 8701fca](https://github.com/EggFine/bEngine/tree/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6)。默认构建不拉取或链接引擎。适配器不改变引擎仓库，也不会自动改变已安装引擎的加载行为。

## 构建与测试

只测编解码器时需要本地 bEngine 源码和 GLM。完整联测还需要 Python 3.9+、stb、cgltf 和 meshoptimizer。复现时使用引擎的 [固定依赖](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/cmake/Dependencies.cmake)，分别为 GLM 1.0.3、stb 21866938、cgltf 85cd6238、meshoptimizer 1.3。

```sh
cmake -S . -B build-be -DCMAKE_BUILD_TYPE=Release \
  -DGLINTBAKE_CLI=OFF \
  -DGLINTBAKE_BENGINE_ROOT=/path/to/bEngine \
  -DGLINTBAKE_GLM_INCLUDE_DIR=/path/to/glm \
  -DGLINTBAKE_BENGINE_IMPORT_TESTS=ON \
  -DGLINTBAKE_STB_INCLUDE_DIR=/path/to/stb \
  -DGLINTBAKE_CGLTF_INCLUDE_DIR=/path/to/cgltf \
  -DGLINTBAKE_MESHOPT_ROOT=/path/to/meshoptimizer
cmake --build build-be --config Release --parallel
ctest --test-dir build-be -C Release --output-on-failure
```

去掉最后四个配置项可只构建编解码器联测。多配置生成器下测试程序位于 `build-be/Release`。完整联测由 [hook.py](../integrations/bengine/hook.py) 在构建目录生成 `Gltf.cpp` 副本，在逐图处理前调用适配器，在原工作队列中跳过已处理的纹理。若关键位置与上游不再匹配，生成过程会中止。`glintbake_gltf` 是用于单对贴图夹具的测试程序。[动态测试](motion.md) 用它读取 10 个材质并导出 BC 解码后的纹理链。

## 在加载器中复用

应用已有 `TextureCook.cpp` 时，仅将 `GlintBake::bengine` 链接到应用。包含 `<glintbake/bengine.hpp>`，在 [Loader::resolveTextures](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/Engine/Assets/Gltf.cpp#L199-L239) 内得到 `cook` 之后、启动 `parallelFor` 之前调用以下代码。`enabled` 由应用的离线导入选项决定。

```cpp
if (enabled && cook && !skin) {
    const auto stats = glintbake::bengine::cookPairs(
        scene.mesh,
        [&](std::size_t i) {
            const auto& job = jobs.at(i);
            if (std::size_t(job.index) != i)
                throw std::logic_error("Reordered glTF jobs");
            return imageBytes(root, *job.texture->image);
        },
        decodePixels, {glintbake::bengine::Mode::automatic, 4});
    // stats.baked and stats.cached count pairs.
}
```

在同一函数原有并行循环中，取到 `t` 后、读取其源图前增加以下判断。它保持进度回调的计数，也避免用单图生成流程覆盖新层级。

```cpp
if (t.format != TextureFormat::RGBA8) {
    report();
    return;
}
```

若应用已有解码好的线性 RGBA8，可直接调用 `encodePair(n, mr, {Mode::automatic, 4})` 并取回 `normal`、`metalRough` 和 `choice`。该接口不读写缓存，调用者需保证同 UV 和相同材质变换。`Mode::fit` 是适配器的默认方法，`Mode::vmf` 更省时。`Mode::automatic` 会按压缩后的误差选择原生、vMF 或拟合，详见[筛选规则](motion.md)。独立命令行工具生成的 KTX2 将粗糙度放在 A，不能直接用作 glTF 金属度粗糙度图。

## 资产约束与缓存

- 仅处理静态、有光照、同 UV 集、相同映射和采样器、同尺寸的线性贴图，要求法线强度与粗糙度乘数均为 1。自动模式跳过最近邻采样。禁用引擎纹理缓存时直接保留 RGBA8 路径。
- 规划时扫描所有材质槽。多次引用同一对贴图可合并。允许同材质把金属度粗糙度图的 R 作为遮蔽。配对冲突、其他不兼容引用或负 Z 法线留给原流程。尺寸与 Z 需要解码后检查，失败时原流程可能再次解码。
- 缓存键由两张源图的编码字节、方法和适配器版本构成。采样器与 UV 状态只影响适用性，命中后从本次导入的占位对象恢复。要求读入和解码规则稳定。更换解码规则或算法时需更新版本常量。命中仍需读取源文件以计算键，随后可省去解码、拟合、筛选和压缩。
- 仅当两份缓存同时可读、格式和尺寸匹配才复用。缺一份时重算整对。每份写入独立进行，成功的条目才设置 `cooked`，可按 bEngine 的约定释放和恢复。沿用原缓存的文件头和长度检查，未增加内容校验。
- 第零级保留原图送入编码器的字节。其余级将法线 XY 写入 BC5、粗糙度写入 BC7 的 G。R、B、A 使用引擎的逐级 2 × 2 缩小与取整。BC7 有损压缩可能让这些通道的解码值随 G 变化。引擎的奇数边缘处理与核心库的精确面积覆盖不同。

## 联测边界

[编解码测试](../tests/bengine.cpp) 对 32 × 32 和 17 × 9 两种尺寸检查所有级别的法线、粗糙度和固定辅助通道，容差为 3 个 8 位码值。两例末级粗糙度均从 69 变为 149，块数据分别为 2,784 和 640 字节。另有变化的遮蔽、金属度与透明度夹具，验证 G 不变时 BC7 输出与原流程一致。

[加载器测试](../tests/gltf.py) 覆盖禁用缓存、首次处理、命中、缺失半对、方法与输入变化、共享贴图、采样器和 UV 冲突、释放恢复及进度计数。尚未在 Vulkan 实机、复杂多材质场景或动态材质参数上验证，默认启用仍需更多证据。

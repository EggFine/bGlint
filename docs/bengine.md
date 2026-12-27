# bEngine 接入与联测

已验证的引擎版本为 [8701fca](https://github.com/EggFine/bEngine/tree/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6)。联测只读取独立的 bEngine 源码目录。常规构建不会拉取或链接 bEngine。

## 复现 CPU 编解码测试

需要本地的 bEngine 源码与 GLM 头文件。以下构建可离线运行，GLM 参数指向包含 `glm/glm.hpp` 的目录。

```sh
cmake -S . -B build-be -DCMAKE_BUILD_TYPE=Release \
  -DGLINTBAKE_CLI=OFF \
  -DGLINTBAKE_BENGINE_ROOT=/path/to/bEngine \
  -DGLINTBAKE_GLM_INCLUDE_DIR=/path/to/glm
cmake --build build-be --config Release --parallel
ctest --test-dir build-be -C Release -V -R bengine
```

[测试](../tests/bengine.cpp) 构造具有交替坡向的法线，比较引擎原生烘焙与 GlintBake 浮点输出送入引擎同一组编码器后的结果。读取每一级解码数据，检查法线 XY、粗糙度和固定遮蔽、金属度、透明度。每个通道允许误差 3 个 8 位码值。这里测试的是特定合成输入。

| 尺寸 | 级数 | 原 BC5 + BC7 字节 | 新 BC5 + BC7 字节 | 末级粗糙度编码 |
| --- | ---: | ---: | ---: | ---: |
| 32 × 32 | 6 | 2,784 | 2,784 | 69 → 149 |
| 17 × 9 | 5 | 640 | 640 | 69 → 149 |

字节数按 `be::textureBytes` 统计。末级码值变化说明拟合结果经过 BC7 编码后仍然可见，无法单独据此判断视觉质量。测试未创建 Vulkan 设备、上传贴图、修改缓存或运行引擎场景。

## 建议的生产接入顺序

1. 在 [Gltf.cpp](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/Engine/Assets/Gltf.cpp#L151-L239) 建立材质级任务，匹配法线槽与金属度粗糙度槽。先限制为相同 UV 集、纹理变换、采样器和尺寸，以及单位法线强度和粗糙度乘数。其他输入保留原流程。无缓存时也保留原有 GPU 生成路径。
2. 在各贴图独立压缩之前调用 `glintbake::bake`。若已有资产任务并行，设置 `threads=1` 避免嵌套线程池。用源贴图字节、用途、UV 状态、材质乘数、方法和算法版本共同构造缓存键。相同粗糙度图配不同法线时需要分别缓存。避免原地覆盖其他材质共享的数据。
3. 直接用 [TextureCook](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/Engine/Assets/TextureCook.hpp#L14-L39) 的块编码函数逐级编码。法线 XY 写入 BC5，粗糙度写入 BC7 的 G。其余通道按原用途从原始数据独立过滤。不要再调用会重新生成层级的单图烘焙函数。
4. 复用引擎现有上传和 [GGX 着色器](https://github.com/EggFine/bEngine/blob/8701fcaa6d36d2bb4d9ffbac8e3d1f8098c5f9b6/Shaders/Model.slang#L135-L149)。CLI 的 RGBA8 KTX2 将粗糙度放在 A 通道，不能直接当成引擎的金属度粗糙度贴图。拟合器暂未模拟着色器全部数值钳位、环境反射及压缩误差。

后续若支持非单位乘数，需要先将强度和粗糙度因子纳入参考反射，明确解码时只应用一次。对于动态修改材质参数的对象，要评估为不同参数重烘焙的成本。

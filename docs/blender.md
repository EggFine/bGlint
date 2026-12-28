# Blender 4.x 材质资产

在 Blender 4.3.2、Cycles CPU 上测试。下面的命令生成含有 UV 球、灯光和可复用材质的独立文件。
导入器在后台空白工程中运行，已有文件会被拒绝。预览 PNG 可省略。

```sh
build/bglint examples/normal.png examples/roughness.png --method ellipse -o demo.ktx2
blender -b --factory-startup --python-exit-code 1 --python tools/bglint_blender.py -- demo.ktx2 --mip 1 --blend demo.blend --preview demo.png
blender -b demo.blend --python-exit-code 1 --python tests/blender.py -- ellipse
```

最后一条是针对上述 128² 示例的重开测试。也可将生成的 blend 加入资产库，或用 Blender 的追加功能导入 Material。
嵌入其他脚本时只需调用 `load_material(path, mip=0)`，返回带有材质节点的对象，不修改场景。着色使用模型自带 UV。内部图像为 Non-Color 和 Channel Packed，导入时颠倒行序并嵌入文件。

- 支持 bGlint 单层普通法线与粗糙度、双峰、各向异性 RGBA8。双峰按两套法线与粗糙度混合材质。各向异性从双角向量解出轴向，转到 Principled BSDF 的旋转与受限宽高比。
- 只读取指定 mip，最多 4,194,304 像素。Blender 对这一层自行过滤。Principled 的切线基、旋转插值、遮蔽和 Fresnel 与运行时存在差异。可用于资产预览，不能替代数值验证。
- 角度和径向拟合依赖光线位置。导入器拒绝这些布局、BC 压缩、损坏或未知文件。guarded 产物需先确认 JSON 的 layout 是 single-xyz-r-v1。

## 2.3 批量结果

将批处理生成的 `report.json` 作为输入，用 `--asset 作业名` 选择材质。
导入前核对对应 KTX2 的长度和 SHA-256。使用 `--peak-preview` 可为径向和
角度布局建立峰值近似。默认拒绝把这两种格式解释成普通法线。
每份材质保留文件名、哈希、预览类型和所选 LOD。交付运行时请保留原始 KTX2。
[完整指令、验证结果和限制](v23/README.md)

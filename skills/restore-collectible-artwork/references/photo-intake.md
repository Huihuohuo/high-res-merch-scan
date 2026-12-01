# 图片检查与简洁引导

## 对用户怎么说

没图：「请发一张周边照片，告诉我它是什么、属于什么规格（如三寸小卡）。取下卡套或卡膜，平放拍摄，镜头与周边平行，光线充足均匀，避开反光。」

信息齐全：「按三寸小卡的常见规格 54×85 mm 处理，先给你高清 PNG。」这是项目规格匹配，不宣称所有厂商都相同。不等待再次确认。

反光遮住人脸：「这块反光盖住了脸部细节，建议换成均匀的散射光，避开灯光直射后再拍一张。」说明问题和一项可操作建议，不讲阈值或拟合参数。

用户已给宽高但单位不明，只问单位；已说型号、尺寸和范围，不再索要同一信息。

## 实际看图，不能机械放行

| 检查项 | 可继续的情况 | 需要重拍或补充 |
| --- | --- | --- |
| glare 反光 | 轻微光泽，主体内容可辨 | 大块高光盖住人脸、字样或图案 |
| sleeve 卡套/卡膜 | 无套膜，或确认不是可拆保护套 | 套膜反光、纹理或边缘遮住内容；建议取下再拍 |
| distortion 畸变 | 平面可通过透视拉正 | 极斜导致一侧严重模糊/压缩、画面扭曲 |
| blur 模糊 | 主要细节可辨 | 虚焦、抖动，人物或文字无法辨认 |
| cutoff 裁边/遮挡 | 四角及目标完整可见 | 手、其他物件或画面边界挡住需要还原的部分 |
| curvature 弯曲 | 平整单页 | PB 明显弯曲、书脊遮挡或跨页设计无法展平 |

先区别实拍干扰与**印在画面里的**反光、手、阴影、颗粒和景深。不知道是否是原设计时保留并说明，不擅自删去。袖套存在但影响不明时先检查，不能当作无影响。

看不清时放大或换更清晰的原文件；遇到损坏、无法解码的图片说明原因，请用户重传 PNG/JPEG，不能伪造看图结论。此流程并非专业扫描质检，也不能判断所有内容是否真实。

## 可测试的记录入口

将会话中已有信息记入 request.json，例如：

~~~json
{"object_type":"小卡","specification":"三寸小卡"}
~~~

明确尺寸时可用：

~~~json
{"object_type":"明信片","dimensions":{"width":100,"height":150,"unit":"mm"},"target":"whole_object"}
~~~

运行（相对技能目录）：

~~~sh
python scripts/intake_artwork.py --request request.json --source source.jpg
~~~

首次返回源文件指纹和 needs_visual_review。AI 实际看本图后保存 review.json；下面仅展示格式，**不能把示例 clear 直接复制成结论**：

~~~json
{
  "source_sha256": "本次源文件的实际 SHA-256",
  "reviewed": true,
  "checks": {
    "glare": "clear", "sleeve": "clear", "distortion": "clear",
    "blur": "clear", "cutoff": "clear", "curvature": "clear"
  }
}
~~~

每项取 clear / minor / blocking / unknown，可另加面向用户的 message。随后：

~~~sh
python scripts/intake_artwork.py --request request.json --source source.jpg --review review.json
~~~

- ready：已记录六项看图结论、尺寸可解析；把返回 geometry 信息用于本图四角准备。
- retake：有 blocking，先请重拍，不生成。
- needs_visual_review：缺少实际检查或有 unknown，继续看图，不能默认为合格。
- needs_information：只补缺失信息。已知型号优先查官网或可靠商品页；记录 dimension_source，不能假造查询结果。
- 无 source：needs_photo；损坏图片、缺项或错图指纹直接报错。

脚本只验证记录与尺寸，不提供视觉识别。自动测试能证明记录门槛有效，不能证明 AI 必然识别所有反光或卡套。无需将这些 JSON、内部状态或脚本参数展示给普通用户。

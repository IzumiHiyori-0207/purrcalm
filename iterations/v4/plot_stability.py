"""Make a standalone review figure from the saved budget and final side render."""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from PIL import Image


ROOT = Path(__file__).resolve().parent
data = json.loads((ROOT/"stability_budget.json").read_text(encoding="utf-8"))
font = FontProperties(fname="C:/Windows/Fonts/msyh.ttc")
plt.rcParams["font.family"] = font.get_name()
plt.rcParams["axes.unicode_minus"] = False
fig = plt.figure(figsize=(15, 9), facecolor="#f4f1eb")
image_axis = fig.add_axes([0.02, 0.14, 0.65, 0.73])
with Image.open(ROOT/"renders"/"01_docked_side.png") as image:
    image_axis.imshow(image, extent=(0, 1, 0, 1), aspect="auto")
    image_axis.set_aspect(image.height/image.width, adjustable="box")
image_axis.set_xlim(0, 1)
image_axis.set_ylim(0, 1)
image_axis.axis("off")
points = data["side_view_projection"]
cg = points["combined_cg"]
foot = points["foot"]
product_cg = points["device_cg"]
projection = points["projection"]
front, rear = points["front"], points["rear"]
teal, orange = "#236b72", "#b35e32"
image_axis.plot([rear[0], front[0]], [rear[1], front[1]], linewidth=7, color=teal, alpha=0.8)
image_axis.plot([cg[0], projection[0]], [cg[1], projection[1]], "--", color=teal, linewidth=1.7)
image_axis.scatter([cg[0]], [cg[1]], color=teal, s=75, zorder=6, edgecolor="white")
image_axis.scatter([product_cg[0]], [product_cg[1]], color=orange, s=60, zorder=6, edgecolor="white")
image_axis.annotate("整机重心估算", xy=product_cg[:2], xytext=(0.75, 0.78),
                    color=orange, fontsize=12, ha="left",
                    arrowprops={"arrowstyle": "-", "color": orange, "linewidth": 1.1})
image_axis.annotate("整套装置重心估算", xy=cg[:2], xytext=(0.63, 0.34),
                    color=teal, fontsize=12, ha="left",
                    arrowprops={"arrowstyle": "-", "color": teal, "linewidth": 1.1})
image_axis.text((rear[0]+front[0])/2, rear[1]-0.045, "硅胶底圈实际接地范围", color=teal,
                fontsize=11, ha="center")

fig.text(0.05, 0.945, "PurrCalm · 一体流线前托充电座稳定性初算", fontsize=23, weight="bold", color="#252c2d")
fig.text(0.05, 0.902, "按质量预算和网格位置估算，结果用于设计判断，待样机称重与实测验证。", fontsize=11, color="#666964")
right = fig.add_axes([0.72, 0.14, 0.25, 0.72])
right.axis("off")
ballast = next(p["mass_g"] for p in data["dock_estimate"]["parts"] if "Low_Steel" in p["part"])
nominal = data["nominal_stability"]
worst = data["sensitivity_worst"]
lines = [
    ("采用的结构", None),
    ("前伸底盘占地", "150 × 120 mm"),
    ("前侧承托高度 / 倾角", "62 mm / 20°"),
    ("前上 / 后下支撑间距", "约 41 mm"),
    ("质量预算", None),
    ("带梳整机", "500 g"),
    ("充电座估算", f'{data["dock_estimate"]["mass_g"]:.0f} g'),
    ("其中低位钢配重", f"{ballast:.0f} g"),
    ("静态计算结果", None),
    ("最小支撑边距", f'{nominal["minimum_edge_margin_mm"]:.1f} mm'),
    ("刚体静倾角估算", f'{nominal["minimum_rigid_body_tilt_deg"]:.1f}°'),
    ("190 mm 高处静推临界", f'{nominal["minimum_horizontal_top_force_to_tip_N"]:.1f} N'),
    ("质量 / 重心范围校核", None),
    ("最小支撑边距", f'{worst["minimum_edge_margin_mm"]["value"]:.1f} mm'),
    ("最小刚体静倾角", f'{worst["minimum_rigid_body_tilt_deg"]["value"]:.1f}°'),
]
y = 0.97
for label, value in lines:
    if value is None:
        right.text(0, y, label, fontsize=13, weight="bold", color="#263f43")
        y -= 0.063
    else:
        right.text(0, y, label, fontsize=10.5, color="#616965")
        right.text(1, y, value, fontsize=11, ha="right", color="#252c2d")
        y -= 0.059
fig.text(0.05, 0.085, "范围校核采用整机 400–650 g，重心前偏 35–85 mm、高 90–155 mm，底座质量 ±15%，另加 50 g 尘物。",
         fontsize=10, color="#5c6461")
fig.text(0.05, 0.055, "计算未计入磁吸拉力。临界静推力假设装置不滑动，碰撞、线缆拉扯、软垫变形和装配公差需实测。",
         fontsize=10, color="#5c6461")
fig.savefig(ROOT/"renders"/"04_stability_check.png", dpi=160, facecolor=fig.get_facecolor())
plt.close(fig)
print(ROOT/"renders"/"04_stability_check.png")

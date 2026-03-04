## FaceSort Pro - 人像智能整理系统

FaceSort Pro 是一个基于人脸识别的**本地桌面工具**，用于对照片库中的人像照片进行自动聚类、命名和分类导出，适合影楼样片整理、家庭相册归档等场景。

项目基于 `face_recognition` 和 `PyQt6`，支持扫描大批量照片，在本地完成检测与聚类，不上传任何图片到云端。

## 功能特性

- **批量人脸扫描**
  - 选择一个照片文件夹，自动遍历其中所有支持格式的图片（JPG/PNG/BMP/WebP 等）。
  - 自动做人脸检测与特征提取，支持多角度（0°/90°/180°/270°）检测。
  - 支持按文件夹级别缓存人脸编码，二次扫描同一文件夹时显著提速。

- **人脸聚类与分组**
  - 根据人脸特征自动聚类，将同一人物的照片归为一个分组。
  - 提供“识别阈值（左松右严）”滑块，可以在“更严格分开不同人”和“更宽松合并同一人”之间调节。
  - 支持“多人照片阈值”，用于控制多人合影在导出时是单人复制还是归入“多人照片”目录。

- **可视化分组管理**
  - 每个分组以卡片形式展示，包括一张人脸缩略图、组内张数和可编辑的人物名称。
  - 支持为每个分组填写姓名（可选），导出时会以该姓名作为目录名。
  - 支持删除整个人物分组，被删除分组独占的原图会统一归入“未识别”目录。

- **导出与预览**
  - 一键导出：根据当前分组结果，把原始照片复制到目标文件夹下的分类目录中：
    - 每个人物一个文件夹。
    - 多人照片根据阈值选项归入“多人照片”。
    - 未识别或被删除分组的照片归入“未识别”。
  - 头像预览导出：将每张检测到的人脸裁剪并缩小，导出到 `FaceSort_头像预览` 目录，方便人工快速检查聚类效果。

- **项目与缓存管理**
  - 自动缓存：每个“照片文件夹”都会在其下方生成一个 `FaceSort_Data` 子目录，用于缓存该文件夹的编码和项目数据，追加新照片或修改旧照片时会自动增量更新。
  - 项目保存/加载：可以将当前扫描结果（分组与姓名）保存为项目文件，后续可在无需重新扫描的前提下恢复当时状态。

## 目录结构

典型使用场景中，一个照片文件夹在扫描后会包含类似结构：

```text
<你的照片文件夹>/
  xxx.jpg
  yyy.jpg
  ...
  FaceSort_Data/
    cache/
      encodings.pkl        # 该文件夹的人脸编码缓存
    projects/
      project.json         # 最近一次保存的项目（可选）
    names.json             # 每个分组的人物名称
    logs/
      facesort.log         # 扫描过程中的详细日志
  FaceSort_头像预览/       # 可选，由“导出头像预览”生成
  FaceSort_导出/           # 可选，由“开始执行（导出分类）”生成
```

应用自身代码结构（仓库根目录）示例：

```text
FaceSort/
  app_data.py      # 数据目录与配置管理
  face_engine.py   # 人脸检测、特征提取与聚类
  face_model.py    # 内存数据模型与分组操作
  ui_main.py       # PyQt6 图形界面
  utils.py         # 图片加载、缩放等工具函数
  requirements.txt
```

## 设计思路与架构

- **分层设计**
  - `face_engine.py`：只负责人脸检测、特征提取和聚类分组，是纯算法层，不依赖 UI。
  - `face_model.py`：作为中间的数据模型层，管理内存中的人脸列表、分组、删除/合并记录等，对上为 UI 提供简洁接口，对下委托 `face_engine` 完成聚类。
  - `ui_main.py`：仅负责界面展示与用户交互，通过调用 `FaceModel` 和 `app_data` 暴露的方法来驱动业务，不直接操作底层算法和文件细节。
  - `app_data.py`：统一管理配置、缓存、项目文件和日志目录，让数据读写位置在一处集中控制，方便后续打包和迁移。
  - `utils.py`：封装图片加载、EXIF 方向校正、缩放等与业务无关的通用工具函数。

- **按“照片文件夹”划分的数据域**
  - 每个被扫描的照片文件夹都拥有自己的 `FaceSort_Data` 子目录，缓存（`cache/encodings.pkl`）、项目（`projects/project.json`）、人物姓名（`names.json`）和日志（`logs/facesort.log`）都与该文件夹绑定。
  - 这种设计使得：
    - 追加、修改、删除照片时，只会影响对应文件夹自己的缓存和项目，不会互相干扰。
    - 用户复制整个照片文件夹到其他电脑时，只要一起带上 `FaceSort_Data`，就能在新环境中恢复之前的整理状态。

- **缓存与项目的协同工作**
  - 缓存层（`encodings.pkl`）按 `(file_path, mtime)` 存储每张图片内所有人脸的编码和小图，用于加速**重新扫描**同一文件夹。
  - 项目文件（`project.json`）记录的是某一次扫描后的全局状态：人脸列表索引、分组结果和每组姓名。
  - 加载项目时会使用缓存还原当时的人脸数据，并直接恢复当时的分组与命名；如果图片内容被修改，会因为 `mtime` 变化而触发重新计算，避免错用旧结果。

- **面向打包的约束**
  - 所有人脸识别和聚类逻辑依赖 `face_recognition`（基于 dlib），不额外引入体量较大的科学计算框架，便于 Windows 下打包。
  - 所有与磁盘读写路径相关的逻辑集中在 `app_data.py` 中，打包为 exe 后只需要保证工作目录和权限合理即可运行，无需修改业务代码。

## 安装与运行

- **Python 版本**：建议 Python 3.10 或 3.11（Windows 环境）
- **系统**：Windows 10/11

1. 克隆仓库并进入目录：

```bash
git clone https://github.com/blingkwan/FaceSort.git
cd FaceSort
```

2. 创建虚拟环境并安装依赖：

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

> `face_recognition` 依赖 `dlib`，在 Windows 上安装时建议优先使用已有的 Python 发行版/编译好的 wheel，或者参考官方文档配置 C++ 编译环境。

3. 运行应用：

```bash
python ui_main.py
```

运行后会弹出图形界面，按界面提示：

1. 点击“选择照片文件夹”，指向你要整理的照片目录。
2. 调整“识别阈值（左松右严）”和“多人照片阈值”（如有需要）。
3. 点击“开始扫描”，等待进度完成。
4. 在中间区域为每个人物填写姓名、删除不需要的人物分组（可选）。
5. 点击“导出头像预览”或“开始执行（导出分类）”完成整理。

## 构建可执行文件（Windows）

本项目推荐使用 `PyInstaller` 打包为单文件 GUI 程序（隐藏控制台窗口），并一并打包 `face_recognition_models` 的模型文件。

### 1. 安装 PyInstaller

```bash
pip install pyinstaller
```

### 2. 确认 `face_recognition_models` 模型目录

在当前虚拟环境中执行（PowerShell / CMD 均可）：

```bash
python -c "import face_recognition_models, os; print(os.path.join(os.path.dirname(face_recognition_models.__file__), 'models'))"
```

终端输出的路径类似于：

```text
C:\path\to\venv\Lib\site-packages\face_recognition_models\models
```

记住这个路径，下面打包时会用到（记作 `<models_dir>`）。

### 3. 打包命令示例（Windows）

在仓库根目录（包含 `ui_main.py` 的目录）下、激活虚拟环境后执行，例如（PowerShell 多行写法）：

```powershell
pyinstaller --onefile --windowed --icon=facesort.ico --name FaceSortPro `
  --add-data="<models_dir>;face_recognition_models\models" `
  ui_main.py
```

其中：

- `--onefile`：打包成单个 exe 文件，便于分发。
- `--windowed`：以 GUI 模式运行，隐藏控制台窗口。
- `--icon=facesort.ico`：指定应用图标，可根据实际路径调整或移除。
- `--name FaceSortPro`：生成的 exe 文件名。
- `--add-data="<models_dir>;face_recognition_models\models"`：
  - 前半部分 `<models_dir>` 是你在上一步获取到的真实路径（例如 `C:\path\to\venv\Lib\site-packages\face_recognition_models\models`）。
  - 后半部分 `face_recognition_models\models` 是 exe 解包后内部的相对路径，需要与运行时期望的目录结构一致，以保证能够加载 `shape_predictor_68_face_landmarks.dat` 等模型文件。

> 说明：在 Windows 下，`--add-data` 的参数格式为 `源路径;目标路径`。如果使用的是较新的 PyInstaller 版本，官方文档中会以 `SOURCE:DEST` 形式展示，但在 Windows 平台仍然使用分号分隔。

打包完成后：

- 生成的 `FaceSortPro.exe` 位于 `dist/FaceSortPro/` 目录下。
- 应用运行时仍会在**被扫描的照片文件夹**下创建/使用 `FaceSort_Data` 子目录，用于缓存、项目文件、姓名记录和日志。

> 小提示：如果之前打过包，建议在重新打包前删除旧的 `build/`、`dist/` 目录以及自动生成的 `FaceSortPro.spec` 文件，以避免旧配置干扰。

## 依赖说明

核心依赖：

- `PyQt6`：图形界面。
- `numpy`：数值计算与图像数组表示。
- `Pillow`：图片加载、缩放与 EXIF 方向校正。
- `face_recognition`：基于 dlib 的人脸检测与特征提取。

开发/打包时可根据需要额外安装：

- `pyinstaller` 或其他打包工具。

## 示例图片

<img src="/docs/images/demo.png" width="800px" />

## 作者

  Kwan 29153152@qq.com
# ADR: architecture assessment of yuliu

Status: maintained by cleararch. Sections 1-3 are regenerated from the code on every check; section 4 holds the decisions agents and people recorded with arch_record_decision.

## 1. Context

52 rules assessed: info 20, n/a 3, pass 21, review 5, warn 3.

## 2. Results

| Rule | Kind | Status | Finding |
|---|---|---|---|
| DEP-01 | auto | pass | dependencies point inward |
| DEP-02 | auto | pass | no dependency cycles |
| DEP-03 | auto | pass | no outward dependency; control flow outward goes through inner interfaces |
| DEP-04 | auto | pass | inner layers do not construct outer types |
| DEP-05 | auto | pass | inner layers use no forbidden libraries |
| DEP-06 | measure | info | inner layers depend on abstractions or entities |
| DEP-07 | auto | pass | no signature in an inner layer uses an outer-layer type |
| DEP-08 | auto | pass | public entries are respected |
| DEP-09 | auto | pass | adapters do not depend on frameworks implementations |
| DEP-10 | auto | pass | no framework base classes or annotations inside |
| DEP-11 | semantic | review | judged per change; see section 4 |
| CMP-01 | semantic | review | judged per change; see section 4 |
| CMP-02 | measure | info | 4 of 151 frequently co-changing file pairs cross component boundaries |
| CMP-03 | measure | info | no interface has 8 or more methods |
| CMP-04 | measure | info | release metadata: CHANGELOG.md, pyproject.toml |
| CMP-05 | measure | info | 6 components; toward CCP (split by change) |
| CMP-06 | semantic | review | judged per change; see section 4 |
| MET-01 | auto | pass | dependencies point at more stable components |
| MET-02 | measure | info | stability and abstractness per component |
| MET-03 | auto | pass | every component has D <= 0.3 |
| MET-04 | measure | warn | D mean 0.63, variance 0.10 |
| MET-05 | auto | pass | no changing component in the zone of pain |
| MET-06 | auto | pass | no component in the zone of uselessness |
| MET-07 | measure | info | no saved release metrics yet (saved automatically at tagged commits) |
| CLS-01 | semantic | review | judged per change; see section 4 |
| CLS-02 | auto | pass | no type switches in inner layers |
| CLS-03 | semantic | review | judged per change; see section 4 |
| CLS-04 | measure | info | no module-level or static mutable state in inner layers |
| STR-01 | measure | info | 1 of 6 component names are technical rather than business terms |
| STR-02 | auto | pass | 0 components declare a public entry; none is bypassed |
| STR-03 | measure | info | no build targets found; boundaries are not enforced by the build |
| STR-04 | auto | pass | every source file belongs to a component |
| BND-01 | measure | info | view and driver files are thin |
| BND-02 | semantic | review | judged per change; see section 4 |
| BND-03 | auto | pass | no SQL text in inner layers (ORM libraries are checked by DEP-05) |
| BND-04 | measure | warn | main holds 43 types and 896 branches |
| BND-05 | measure | info | 0 partial boundaries (interface and its only implementations in one component) |
| TST-01 | auto | pass | production code does not depend on tests |
| TST-02 | measure | info | 0 test files exercise inner layers directly, 33 go through outer layers |
| TST-03 | measure | warn | 0 test references to component internals, 2 tests coupled to 8 or more production files |
| TST-04 | auto | pass | no test-support code inside production components |
| TST-05 | measure | info | 0 inner components have no tests; 0 platform ties in inner layers |
| EMB-01 | auto | n/a | no hardware or platform layer detected |
| EMB-02 | auto | n/a | no hardware or platform layer detected |
| EMB-03 | auto | pass | no platform conditionals in inner layers |
| EMB-04 | auto | n/a | no hardware or platform layer detected |
| DEC-01 | measure | info | architecture debt: 0 baselined problems, 0 exceptions |
| DEC-02 | measure | info | external libraries per layer; inner layers use 0 |
| DEC-03 | measure | info | change rate per component (boundaries belong between different rates) |
| DEC-04 | measure | info | 0 interfaces are neither implemented nor used; 0 have one implementation; 2 are used but implemented structurally or not at all |
| DEC-05 | measure | info | 3 deployable units found |
| DEC-06 | measure | info | decoupling mode: deployment-level or service-level |

## 3. Metrics and features for decisions without a single answer

### DEP-03

no outward dependency; control flow outward goes through inner interfaces

```json
{
  "inner_abstractions": 0,
  "inner_abstractions_implemented_outside": 0,
  "outward_dependencies": 0
}
```

### DEP-06

inner layers depend on abstractions or entities

```json
{
  "cross_component_dependencies_from_inner_layers": 0,
  "on_concrete_only": 0
}
```

### CMP-02

4 of 151 frequently co-changing file pairs cross component boundaries

```json
{
  "co_changing_pairs": 151,
  "pairs_across_components": 4,
  "pairs_within_components": 147,
  "window_days": 90
}
```
- packaging/README.md + src/yuliu/__init__.py: 4 commits together (100%)
- packaging/yuliu_macos.spec + src/yuliu/__init__.py: 4 commits together (100%)
- packaging/yuliu_macos.spec + src/yuliu/app.py: 3 commits together (75%)
- packaging/yuliu_macos.spec + src/yuliu/main_window.py: 3 commits together (75%)

### CMP-03

no interface has 8 or more methods

```json
{
  "interfaces": 2,
  "max_methods": 6,
  "wide_interfaces": 0
}
```

### CMP-04

release metadata: CHANGELOG.md, pyproject.toml

```json
{
  "change_log": true,
  "found": [
    "CHANGELOG.md",
    "pyproject.toml"
  ],
  "version_file": true
}
```

### CMP-05

6 components; toward CCP (split by change)

```json
{
  "co_changes": 151,
  "components": 6,
  "cross_component_co_changes": 61,
  "files_per_component": {
    "android": 13,
    "android-app": 31,
    "android-app-src-main-cpp": 2,
    "packaging": 1,
    "src-yuliu": 30,
    "src-yuliu-system": 5
  }
}
```

### MET-02

stability and abstractness per component

```json
{
  "src-yuliu": {
    "A": 0.02,
    "D": 0.313,
    "I": 0.667,
    "layer": "frameworks"
  },
  "src-yuliu-system": {
    "A": 0.059,
    "D": 0.941,
    "I": 0.0,
    "layer": "adapters"
  }
}
```

### MET-04

D mean 0.63, variance 0.10

```json
{
  "mean": 0.627,
  "outliers": [],
  "variance": 0.099
}
```

### MET-07

no saved release metrics yet (saved automatically at tagged commits)

```json
{
  "saved": []
}
```

### CLS-04

no module-level or static mutable state in inner layers

### STR-01

1 of 6 component names are technical rather than business terms

```json
{
  "component_names": [
    "android",
    "app",
    "cpp",
    "packaging",
    "system",
    "yuliu"
  ],
  "technical": [
    "app"
  ],
  "technical_ratio": 0.17
}
```

### STR-02

0 components declare a public entry; none is bypassed

```json
{
  "components": 6,
  "components_with_public_entry": []
}
```

### STR-03

no build targets found; boundaries are not enforced by the build

```json
{
  "targets": 0
}
```

### BND-01

view and driver files are thin

### BND-04

main holds 43 types and 896 branches

```json
{
  "branches": 896,
  "main_files": 45,
  "types": 43
}
```
- To decide: Is everything in main object creation, configuration and start-up? Move business logic inward.

### BND-05

0 partial boundaries (interface and its only implementations in one component)

### TST-02

0 test files exercise inner layers directly, 33 go through outer layers

```json
{
  "test_files": 34,
  "test_only_inner_layers": 0,
  "tests_through_outer_layers": 33
}
```
- To decide: Do business-rule tests call use cases directly, without UI, database or framework?

### TST-03

0 test references to component internals, 2 tests coupled to 8 or more production files

```json
{
  "tests_coupled_to_many_files": 2,
  "tests_using_internals": 0
}
```
- android/tests/Smoke.java: depends on 8 production files
- android/tests/ModelProbe.java: depends on 8 production files

### TST-05

0 inner components have no tests; 0 platform ties in inner layers

```json
{
  "inner_components": [],
  "platform_ties_in_inner": 0,
  "without_tests": []
}
```

### DEC-01

architecture debt: 0 baselined problems, 0 exceptions

```json
{
  "baseline_debt": 0,
  "exceptions": 0,
  "expired_exceptions": 0
}
```

### DEC-02

external libraries per layer; inner layers use 0

```json
{
  "?": [
    "AppKit",
    "ApplicationServices",
    "PySide6",
    "builtins",
    "contextlib",
    "ctypes",
    "dataclasses",
    "functools",
    "hashlib",
    "http",
    "io",
    "json",
    "numpy",
    "os",
    "pathlib",
    "plistlib",
    "pytest",
    "queue",
    "shlex",
    "shutil",
    "subprocess",
    "sys",
    "threading",
    "time",
    "types",
    "unittest",
    "uuid",
    "winreg",
    "zipfile"
  ],
  "adapters": [
    "AppKit",
    "ApplicationServices",
    "Quartz",
    "__future__",
    "ctypes",
    "dataclasses",
    "logging",
    "pathlib",
    "plistlib",
    "pynput",
    "subprocess",
    "sys",
    "threading",
    "time",
    "typing",
    "uiautomation"
  ],
  "frameworks": [
    "PySide6",
    "__future__",
    "algorithm",
    "argparse",
    "atomic",
    "builtins",
    "chrono",
    "concurrent",
    "ctypes",
    "dataclasses",
    "difflib",
    "hashlib",
    "io",
    "jni",
    "json",
    "llama",
    "logging",
    "math",
    "memory",
    "mutex",
    "numpy",
    "os",
    "pathlib",
    "platform",
    "plistlib",
    "pynput",
    "queue",
    "re",
    "secrets",
    "sherpa-onnx"
  ],
  "main": [
    "android",
    "com",
    "hashlib",
    "importlib",
    "java",
    "javax",
    "json",
    "org",
    "os",
    "pathlib",
    "platform",
    "shutil",
    "subprocess",
    "sys",
    "tarfile",
    "tempfile",
    "zipfile"
  ]
}
```

### DEC-03

change rate per component (boundaries belong between different rates)

```json
{
  "commits_per_component": {
    "android": 1,
    "android-app": 1,
    "android-app-src-main-cpp": 1,
    "packaging": 7,
    "src-yuliu": 12,
    "src-yuliu-system": 3
  },
  "window_days": 90
}
```

### DEC-04

0 interfaces are neither implemented nor used; 0 have one implementation; 2 are used but implemented structurally or not at all

```json
{
  "interfaces": 2,
  "unused": 0,
  "used_without_explicit_implementation": 2,
  "with_one_explicit_implementation": 0
}
```

### DEC-05

3 deployable units found

```json
{
  "deployable_units": [
    ".",
    "android/app/src/main",
    "android/tests"
  ]
}
```

### DEC-06

decoupling mode: deployment-level or service-level

```json
{
  "build_targets": 0,
  "components": 6,
  "decoupling_mode": "deployment-level or service-level"
}
```

## 4. Recorded decisions

- **DEP-11** (2026-12-25, lead-agent): 通过（首版） Reason: 平台差异集中在 yuliu/system 的适配器与工厂；controller、transcript 等内层没有按平台或实现类型复制的条件分支。唯一与 DPI 有关的转换位于 overlay 的边界绘制层。
- **CMP-01** (2026-12-25, lead-agent): 有条件通过（单应用首版） Reason: 首版只有终端用户这一类主要行为者。app.py 负责组装与后台任务，controller.py 负责会话编排，main_window.py 负责视图，按变更原因分文件。若以后出现插件作者、团队管理员或自动更新等独立行为者，再按行为者拆分组件；当前不提前拆。
- **CMP-06** (2026-12-25, lead-agent): 通过 Reason: 跨模块共享的是协议、纯函数和固定测试模型，没有把变更原因不同的相似业务分支合并。主窗口状态文案与悬浮胶囊的绘制/交互目的不同，分别保留。
- **CLS-03** (2026-12-25, lead-agent): 通过 Reason: SystemInput 协议、TranscriptState 的请求/回调与 Corrector 接口都以调用方的需要定义，没有暴露 llama-server 或 ASR 内部结构。模型结果通过小的 CorrectionOutcome 数据传递。
- **BND-02** (2026-12-25, lead-agent): 部分通过（首版取舍） Reason: MainWindow 直接选择状态文案和表单状态，尚未把 presenter/view-model 独立成类。对单窗口单语言首版这是降低复杂度的取舍；核心会话状态已经在 controller/transcript，若新增第二视图、主题或本地化，应抽出 ViewModel 并补测试。
- **CMP-01** (2026-12-25, lead-agent): 通过（v0.2 复核） Reason: 本次新增的 autostart.py 只对应当前用户管理登录项这一职责；app.py 负责应用生命周期、后台启动与设置协调；main_window.py 只拥有设置表单与状态展示。首版仍只有终端用户这一类行为者，未把多个行为者的规则合并进同一模块。若以后增加设备管理、团队策略或插件分发等行为者，再按其拆分。
- **CMP-01** (2026-12-26, lead-agent): 通过（v0.2 配置升级复核） Reason: 仍然是单用户桌面应用的同一类行为者：main_window 只负责设置/模型来源表单的展示与校验，hotkey_capture 负责按键录入控件，model_sources 只负责下载与解压，asr_service 只负责 OpenAI 兼容识别服务适配。新增逻辑按职责拆成独立模块，没有把多个行为者的规则合并进一个类。若以后增加团队策略、插件分发或托管服务管理，再按行为者拆分组件。
- **CMP-01** (2026-12-26, lead-agent): 通过（v0.2 冲突检测/收尾修复复核） Reason: 仍是同一类使用者（单个桌面用户）的应用。新增的 hotkey_conflicts 只有纯规则与系统占用探测，asr.py 的 drain 与 controller 的 token 逻辑都属于现有识别/会话组件；main_window 新增的是同一设置表单的冲突提示，不是新行为者。app.py / main_window.py 变大已在 docs/06 作为 P3 可维护性改善列出，但不构成本轮架构阻塞。
- **CMP-01** (2026-12-26, lead-agent): 通过（模型卡片双窗口复核） Reason: 仍是单个桌面用户的行为。model_cards 是纯数据/映射，model_windows 与 main_window 是同一用户界面的不同窗口视图，没有把多个行为者或访问策略混在一起。app.py 的卡操作方法只是把已有模型生命周期操作接到窗口事件；app 约 50 个方法、main_window 约 46 个方法，虽仍偏大，但已把模型配置 UI 分开。将下载任务/presenter 继续从 app 拆出已列入 docs/06 的 P3，不构成本轮阻塞。
- **CMP-01** (2026-12-26, agent): 通过：本次 Windows 管理员权限检查与收尾纠错改动仍服务于同一类桌面用户，没有合并不同行为者的规则。 Reason: 平台令牌检查留在 system 适配层，权限建议由 app 的权限协调逻辑判定，main_window 只展示传入的文字；无新增跨层业务逻辑。app.py 与 main_window.py 规模偏大属既有维护性事项（docs/06 已列为 P3），本次未新增并行职责，不构成本轮阻塞。
- **CMP-01** (2026-12-26, agent): Android 模块各有一类使用者：悬浮窗及页面只服务听写者，服务编排自身状态，Press 管手势，Utterance 管收音，Recognizer/JNI 只管模型。构建脚本只服务构建维护者，独立测试包只服务验证者。主包未混入测试代码、设备控制或桌面流程。 Reason: 检查本次新增 Android 模块，输入手势、UI、采集、推理、构建与试验职责分离。
- **CMP-01** (2026-12-26, agent): 已核对新主线的安卓工作：测试脚本只为验证人员检查离线包、手势及同签名条件，使用说明面向安装和构建人员；不在正式应用中加入测试逻辑，不改变桌面行为。

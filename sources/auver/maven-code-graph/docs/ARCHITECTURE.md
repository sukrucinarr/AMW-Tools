# maven-code-graph 技术文档

## 一、索引流程 (`maven-code-graph init`)

```
┌──────────────────────────────────────────────────────────┐
│                    maven-code-graph init                 │
└──────────────────────┬───────────────────────────────────┘
                       │
                       ▼
         ┌─────────────────────────┐
         │  project/detector.ts    │
         │  detectProject()        │
         │  从 cwd 向上找 pom.xml   │
         │  → ProjectInfo          │
         └────────────┬────────────┘
                      │
                      ▼
         ┌─────────────────────────┐
         │  project/state.ts       │
         │  isStale()              │
         │  比较 pom.xml SHA-256    │
         │  → stale? 继续 : 跳过    │
         └────────────┬────────────┘
                      │ (stale)
                      ▼
         ┌─────────────────────────────────────────────┐
         │  dependency/resolver.ts                     │
         │  resolveDependencies()                      │
         │                                            │
         │  主路径:                                    │
         │  mvn -f pom.xml                            │
         │    dependency:build-classpath               │
         │    -DincludeScope=compile                   │
         │  → 拿到所有 .jar 的绝对路径                   │
         │                                            │
         │  解析路径得到 G:A:V:                         │
         │  ~/.m2/repository/                          │
         │    {groupId}/.../{artifactId}/{version}/    │
         │    {artifactId}-{version}.jar               │
         │                                            │
         │  检查同级 -sources.jar 是否存在               │
         │  → ResolvedDependency[]                     │
         │                                            │
         │  降级路径 (mvn 不可用):                       │
         │  xml2js 解析 pom.xml → 构造 ~/.m2 路径       │
         └────────────┬────────────────────────────────┘
                      │
                      ▼
         ┌─────────────────────────────────────────────┐
         │  project/state.ts                           │
         │  diffDependencies(oldState, resolved)       │
         │  比对上次索引的依赖列表                        │
         │  → 只挑出新增/版本变更的依赖                   │
         │  → 未变的依赖直接复用旧索引                     │
         └────────────┬────────────────────────────────┘
                      │ (需要索引的依赖列表)
                      ▼
         ┌─────────────────────────────────────────────┐
         │  indexer/indexer.ts                         │
         │  processBatch(deps, concurrency)             │
         │                                             │
         │  并行处理 (并发数 = os.cpus(),                │
         │            可通过 MCG_CONCURRENCY 覆盖):       │
         │                                             │
         │  对每个 dep (并行的 worker 抢占):              │
         │    ① content_hash = SHA-256(mtime+size)      │
         │    ② upsertArtifact → artifacts 表           │
         │    ③ isArtifactIndexed? → 已索引则跳过        │
         └────────────┬────────────────────────────────┘
                      │ (未索引)
                      ▼
         ┌──────────────────────────────────────────────┐
         │  parser/jar-scanner.ts                       │
         │                                             │
         │  ┌─ hasSource=true → scanSourceJar()         │
         │  │   → yauzl 解压 -sources.jar               │
         │  │   → tree-sitter-java AST 解析              │
         │  │   → 索引所有类 + 只索引 public 方法          │
         │  │   → 提取: 类名、继承、方法签名、参数名、     │
         │  │           Javadoc、泛型                    │
         │  │                                           │
         │  └─ hasSource=false → scanClassJar()         │
         │      → yauzl 解压主 JAR 中的 .class 文件      │
         │      → classfile-parser.ts 字节码解析         │
         │      → 索引所有类 + 只索引 public 方法          │
         │      → 提取: 类名、继承、方法签名、参数类型     │
         │      → 无参数名、无 Javadoc                   │
         │      → Fernflower 不在此阶段调用               │
         │                                             │
         │  写入 SQLite (每类一个事务):                  │
         │    nodes:     INSERT (className, kind,       │
         │                       superClass,            │
         │                       interfaces)            │
         │    edges:     INSERT extends/implements      │
         │    methods:   INSERT (name, signature,       │
         │                      returnType, params,     │
         │                      Javadoc)                │
         │    nodes_fts: 触发器自动同步 FTS5             │
         └────────────┬─────────────────────────────────┘
                      │
                      ▼
         ┌─────────────────────────┐
         │  project/state.ts       │
         │  writeState()           │
         │  写入 .maven-codegraph/  │
         │       state.json        │
         └─────────────────────────┘
```

## 二、查询流程

### 2a. 搜索类 (`maven-code-graph search <关键词>`)

```
  search "Payment"
       │
       ▼
  ensureIndexed() → pom hash 比对 → 需要则增量索引
       │
       ▼
  db/queries.ts  searchNodes()
       │
       ├─ 有项目 deps 范围:
       │   SELECT FROM nodes_fts MATCH ?
       │   JOIN nodes, artifacts
       │   WHERE artifact IN (项目依赖列表)
       │   ORDER BY rank LIMIT 20
       │
       └─ --all 全局:
           SELECT FROM nodes_fts MATCH ?
           ORDER BY rank LIMIT 20
       │
       ▼
  输出: className [kind]
         groupId:artifactId:version
```

### 2b. 查看类详情 (`maven-code-graph class <全限定名>`)

```
  class com.example.PaymentService [--type source|docs|signatures]
       │
       ▼
  getNodeByFQN(name, deps) → 拿到 node + artifact
       │
       ├─ --type signatures (默认):
       │   source-parser.ts
       │   javap -cp jarPath className
       │   → 过滤输出 → 打印
       │
       └─ --type source / docs:
           source-parser.ts
           getClassSource(jarPath, hasSource, className, type)
             │
             ├─ 有 -sources.jar? → 直接返回 .java 源码
             │
             └─ 无 source?
                 ├─ Fernflower 缓存存在? → 返回反编译结果
                 └─ 否则 → Fernflower 按需反编译 + 缓存
             │
             ▼
           analyzeSource() → parseJavaSource(tree-sitter)
             │
             ├─ type=source → 返回完整源码
             └─ type=docs   → 返回 Javadoc
```

### 2c. 查找实现类 (`maven-code-graph implementations <接口名>`)

```
  implementations com.example.PaymentService
       │
       ▼
  findImplementations(className, deps)
       │
       ▼
  WITH RECURSIVE 遍历 edges 表:
    从 implements className 出发
    → 递归查找 extends/implements 子类
    → 返回所有实现类列表
```

## 三、数据存储架构

```
~/.maven-codegraph/
├── artifacts.db          ← 全局 SQLite (所有项目共享)
│   ├── artifacts         ← Maven G:A:V → jarPath 映射
│   ├── nodes             ← 类/接口/枚举/注解
│   ├── edges             ← extends / implements 关系
│   ├── methods           ← 方法签名 + 参数 + Javadoc
│   ├── nodes_fts         ← FTS5 trigram 全文搜索
│   └── schema_version    ← 版本迁移
│
└── decompiled/           ← Fernflower 反编译缓存 (仅按需触发)
    └── {sha256}.jar      ← key = SHA-256(jarPath+mtime+size)

{项目}/.maven-codegraph/
└── state.json            ← 项目状态 (每 pom.xml 一个)
    {
      pomHash: "...",      ← pom.xml SHA-256
      dependencies: [...], ← 依赖列表 G:A:V
      lastIndexedAt: 123
    }
```

## 四、DB 表结构

### artifacts — Maven 依赖 JAR 元数据

| 列 | 类型 | 说明 |
|----|------|------|
| id | INTEGER PK | |
| group_id | TEXT | Maven groupId |
| artifact_id | TEXT | Maven artifactId |
| version | TEXT | 版本号 |
| jar_path | TEXT | JAR 文件绝对路径 |
| has_source | INTEGER | 是否有 -sources.jar (0/1) |
| content_hash | TEXT | JAR 内容摘要 (mtime+size 的 SHA-256) |
| indexed_at | INTEGER | 索引时间戳 (ms) |

UNIQUE(group_id, artifact_id, version)

### nodes — 类/接口/枚举/注解

| 列 | 类型 | 说明 |
|----|------|------|
| id | INTEGER PK | |
| artifact_id | INTEGER FK→artifacts | 所属 JAR |
| name | TEXT | 全限定名: com.example.Foo |
| simple_name | TEXT | 简单名: Foo |
| kind | TEXT | class / interface / enum / annotation |
| super_class | TEXT | 父类全限定名 |
| interfaces | TEXT(JSON) | 实现接口列表 |
| access_flags | TEXT(JSON) | 访问修饰符 |
| signature | TEXT | javap 风格类签名 |
| file_path | TEXT | JAR 内路径 |

UNIQUE(artifact_id, name)

### edges — 继承/实现关系

| 列 | 类型 | 说明 |
|----|------|------|
| id | INTEGER PK | |
| source_node_id | INTEGER FK→nodes | 子类/实现类 |
| target_node_name | TEXT | 父类/接口全限定名 |
| kind | TEXT | extends / implements |
| artifact_id | INTEGER FK→artifacts | |

### methods — 方法详情

| 列 | 类型 | 说明 |
|----|------|------|
| id | INTEGER PK | |
| node_id | INTEGER FK→nodes | 所属类 |
| name | TEXT | 方法名 |
| signature | TEXT | 完整签名: "public List<Foo> getFoo(Long id)" |
| return_type | TEXT | 返回类型 |
| parameter_types | TEXT(JSON) | 参数类型数组 |
| parameter_names | TEXT(JSON) | 参数名数组 |
| access_flags | TEXT(JSON) | {isPublic, isStatic} |
| docstring | TEXT | Javadoc |

UNIQUE(node_id, name, signature)

### nodes_fts — 全文搜索 (FTS5)

外部内容表 (content='nodes')，trigram 分词。通过 INSERT/UPDATE/DELETE 触发器自动与 nodes 表同步。

搜索列: name, simple_name, signature, docstring

## 五、关键设计决策

| 决策 | 做法 | 原因 |
|------|------|------|
| 依赖解析 | `mvn dependency:build-classpath` 为主 | 拿到 Maven 实际 resolve 的精确版本，避免自己算传递依赖 |
| 增量索引 | diffDependencies 比对 + 只处理变更 | pom 不变则跳过，新增/版本变更的 dep 才索引 |
| 并行处理 | Worker pool，并发数 = os.cpus() | JAR 间独立，CPU 密集任务可线性加速 |
| 源码获取 | 优先用 `-sources.jar` | sources.jar 已有完整源码、参数名、Javadoc |
| 无源码处理 | 字节码解析 (.class → classfile-parser) | 比 Fernflower 快 ~300x，类名+方法签名足够搜索和实现查找 |
| Fernflower | 仅按需触发 (--type source/d docs) | 反编译从索引关键路径移除，延后到实际查看时 |
| 方法过滤 | 索引只取 public 方法 | AI 编码时只能调用 public API，省 ~70% 方法索引量 |
| 类别保留 | 所有类全索引 (含 package-private) | search 和 implementations 需要完整类图 |
| 代码解析 | tree-sitter-java AST | 比正则准确，能拿到泛型、参数名、修饰符 |
| 搜索 | FTS5 trigram | 支持中文/日文类名，毫秒级 |
| 状态管理 | pom.xml SHA-256 hash 比较 | 比时间戳可靠，pom 不变就不重建索引 |
| 继承查找 | SQLite WITH RECURSIVE | 一条 SQL 递归，不用在应用层循环 |
| DB 全局共享 | ~/.maven-codegraph/artifacts.db | 同 JAR 多项目引用只解析一次 |
| 状态按 pom 独立 | .maven-codegraph/state.json | 多模块项目每个 pom 独立管理 |

## 六、JAR → 可读代码 转换路径

```
JAR 文件
  │
  │  【索引阶段 — scanSourceJar / scanClassJar】
  │
  ├─ 有 -sources.jar
  │    → yauzl 解压 .java 源文件
  │    → tree-sitter-java AST 解析
  │    → 索引所有类 + 只取 public 方法
  │    → 提取: 类名、继承、方法签名、参数名、Javadoc
  │
  └─ 无 -sources.jar
       → yauzl 解压主 JAR 中 .class 文件
       → classfile-parser.ts 字节码解析
       → 索引所有类 + 只取 public 方法
       → 提取: 类名、继承、方法签名、参数类型 (JVM descriptor)
       → 无参数名、无 Javadoc
       → Fernflower 不在此阶段调用
       
  │  【查询阶段 — source-parser.ts (仅 --type source/docs)】
  │
  ├─ 有 -sources.jar? → 直接返回 .java 源码
  │
  └─ 无 source?
      ├─ Fernflower 缓存存在? → 返回反编译结果
      └─ 否则 → Fernflower 按需反编译 + 缓存到 ~/.maven-codegraph/decompiled/
       
  降级路径:
       → sources.jar → 返回源码
       → decompiled 缓存 → 返回反编译结果
       → javap -cp jarPath className → 返回字节码签名
```

## 七、文件清单

```
src/
├── cli.ts                  # Commander CLI 入口 (5 个命令)
├── types.ts                # TypeScript 类型定义
├── project/
│   ├── detector.ts         # 从 cwd 向上找 pom.xml + SHA-256 hash
│   └── state.ts            # pom hash 比对 + state.json 读写 + diffDependencies
├── dependency/
│   └── resolver.ts         # mvn build-classpath / xml2js 降级
├── db/
│   ├── index.ts            # SQLite 连接 + schema 初始化
│   ├── schema.sql          # DDL 定义 (独立文件, 可审计)
│   └── queries.ts          # 所有查询: search, getNode, findImpls, stats
├── indexer/
│   └── indexer.ts          # 并行编排: ensureIndexed → diffDependencies → processBatch
└── parser/
    ├── jar-scanner.ts      # JAR 解压 + 双路径索引 (source/bytecode) + Fernflower 按需
    ├── java-parser.ts      # tree-sitter-java AST 解析 (支持 publicOnly)
    ├── classfile-parser.ts # JVM .class 字节码解析 (轻量, 提取类名+继承+方法签名)
    └── source-parser.ts    # 按需查看: getClassSource (复用 java-parser + Fernflower)
```

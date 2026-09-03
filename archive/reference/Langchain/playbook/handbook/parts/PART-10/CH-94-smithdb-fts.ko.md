```json
{
  "id": "HB-94-smithdb-fts",
  "title": "(부록) SmithDB Full-Text Search: object storage용 inverted index",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-10",
  "chapter": "CH-94",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage/article.md",
      "url": "https://www.langchain.com/blog/full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage",
      "title": "full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-smithdb/article.md",
      "url": "https://www.langchain.com/blog/introducing-smithdb",
      "title": "introducing-smithdb",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) SmithDB Full-Text Search: object storage용 inverted index

이 부록은 LangSmith를 떠받치는 데이터 계층 **SmithDB**가 어떻게 object storage 위에서 agent trace에 대한 full-text search와 JSON filtering을 sub-second로 제공하는지, 그 inverted index 설계를 깊이 파고든다. 핸드북 본문의 관점에서 이 챕터는 "trace를 어떻게 저장·인덱싱하는가"라는 인프라 질문에 대한 EVIDENCE 자료다. trace observability의 운영 정책은 Part 10의 다른 챕터, eval 메커니즘은 Part 8, durable execution/checkpoint는 CH-11을 정본으로 한다. 여기서 다루는 내용은 제품 내부 구현이며 normative API가 아니다 — 정확한 시그니처는 모두 discovery-only로 표기한다.

## 핵심 개념 (Mental Model)

SmithDB는 LangSmith의 agent observability 전용으로 만든 분산 데이터베이스로, Rust로 작성되었고 Apache DataFusion 쿼리 엔진과 Vortex 파일 포맷 위에 LangSmith 워크로드에 맞춘 커스터마이징을 얹었다 [src: introducing-smithdb]. 세 가지 구성요소 — 내구성 trace 데이터를 위한 object storage, segment 메타데이터를 담는 작은 Postgres metastore, 그리고 stateless한 ingestion·query·compaction 서비스 — 로 이루어진다 [src: introducing-smithdb]. 핵심 설계 원칙은 "compute는 stateless하게, durable 데이터는 object storage에"이며, 그 결과 로컬 디스크 관리 없이 노드 추가만으로 스케일된다 [src: introducing-smithdb].

agent trace는 전통적인 로그와 데이터 특성이 정반대다. 일반 로그 엔진은 수십억 개의 *작은* 문서를 인덱싱하지만, SmithDB는 수십억 개의 *거대한* 문서를 인덱싱한다 — `inputs`와 `outputs` 필드가 전체 바이트의 압도적 대부분을 차지하며 1MB+ 페이로드가 흔하고 일부는 수백 MB에 달한다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 이 때문에 source:index 비율도 뒤집힌다. 로그는 보통 약 1:1.25지만 LangSmith agent trace에서는 평균이 약 1:1.9로 관측되었다(보고된 결과) [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 인덱스 없이 content 필터를 돌리면 세 행을 반환하려고 수 GB를 스캔하는 재앙이 되므로, inverted index가 full payload scan을 막는 핵심 장치다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

inverted index의 멘탈 모델은 교과서 뒤의 색인과 같다 — term을 한 번 찾으면 그 term을 언급한 페이지로 바로 점프한다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 세 가지 개념이 토대다: **term**(인덱싱 단위 — JSON path, keyed value, text token), **posting**(term을 담은 document ID의 정렬된 집합), **position**(document 내 term의 위치 — phrase search를 가능케 함) [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

두 번째 제약은 object storage 자체다. 쿼리 비용은 대략 **(object storage에 보낸 요청 수) × (요청당 읽은 바이트 수)** 에 비례하고, 각 요청은 수십~수백 ms의 latency를 갖는다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 따라서 큰 postings/positions 리스트를 "필요한지 알기도 전에" 미리 가져오면 그 fetch가 쿼리 전체를 지배한다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. SmithDB의 인덱스 레이아웃은 storage layout부터 query execution까지 이 제약을 중심으로 설계되었다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

## 아키텍처 다이어그램 (mermaid/ascii)

SmithDB 전체 구조와, 그 안에서 inverted index가 어디에 위치하는지를 함께 그린다.

```mermaid
flowchart TB
  subgraph Services["Stateless services"]
    ING["Ingestion service<br/>(write-optimized segments)"]
    QRY["Query service<br/>(DataFusion plans)"]
    CMP["Compaction service<br/>(index merge, TTL, deletes)"]
  end
  META["Postgres metastore<br/>(segment metadata, delete/upgrade vectors)"]
  subgraph OS["Object storage (durable)"]
    DATA["Core event data files<br/>(Vortex rows)"]
    IDX["Inverted index files<br/>(sibling to data)"]
  end
  ING --> DATA
  ING --> META
  CMP --> DATA
  CMP --> IDX
  QRY --> META
  QRY --> DATA
  QRY --> IDX
```

inverted index 파일은 core run 데이터와 **별도 파일**로 보관된다. positions 컬럼만으로도 다른 모든 컬럼을 한 자릿수 배 압도하므로, 인덱스를 sibling 파일로 떼어 index construction/merge를 core write path와 디커플링했다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 한 row group의 내부 구조는 다음과 같다.

```
row group (byte-budgeted: 32MB postings / 64MB term-string)
┌──────────────────────────────────────────────────────────┐
│ term      : FST(term -> ordinal)        ← 압축 바이트 자체가 색인 │
│ term_info : doc count + postings/positions offsets         │
│ postings  : 128-doc blocks of bitpacked deltas (+VInt tail)│
│ positions : 동일 인코딩 (term_value 에만 존재)              │
└──────────────────────────────────────────────────────────┘
 lookup = FST walk → term_info offset → postings byte-range fetch
          (non-phrase 쿼리는 positions 컬럼을 아예 열지 않음)
```

term_key(path 존재)는 document 수준 질문이므로 positions 컬럼을 통째로 건너뛴다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

## 코드 워크스루 (annotated)

SmithDB의 쿼리 표면은 세 predicate family로 압축된다. 아래는 그 쿼리 형태를 의사코드로 옮긴 것이며, 정확한 함수 시그니처는 공식 docs 캐싱이 필요하다(discovery-only).

```text
# 1) path existence — 이 document에 key K가 있는가?
json_key(inputs, "author.name")
json_key(inputs, "author.%")      # key path 자체에 LIKE (prefix/suffix/infix)

# 2) keyed value — key K가 값 V를 갖는가?
json_key_search(inputs, "author.name", "Jane")
json_key_search(inputs, "title", "latency regression")  # phrase = 인접성 요구

# 3) full-text — 인덱싱된 임의의 값이 Q에 매치되는가?
search(error, "timeout")          # 텍스트 컬럼 직접
search(inputs, "latency regression")  # 모든 JSON value 가로질러
```

위 세 형태는 각각 `term_key` 읽기, 두 컬럼 교집합, `term_value` 교집합으로 매핑된다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 핵심은 keyed-search와 full-text를 row group당 **하나의 FST**로 접는 트릭이다 — `term_value` 엔트리를 `{token}\0{flattened_path}` 형태로 저장한다.

```text
# FST 엔트리 인코딩: 토큰과 경로를 NUL로 결합
"timeout\0outputs.tool.result"
"timeout\0error.message"

# keyed search  → 정확한 FST lookup
# full-text     → "token\0" prefix scan (그 토큰이 등장한 모든 path를 walk)
```

이 인코딩 덕에 keyed search는 exact lookup이 되고, full-text search는 `token\0`에 대한 prefix scan이 된다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. posting/position 디코딩 경로는 128-element 블록 단위로 동작한다.

```text
posting list per term:
  [block of 128 docs][block of 128][... ][VInt tail < 128]
  - 블록 내: 연속 doc ID 사이의 delta 를 bitpack (max delta 에 맞춘 최소 width)
  - dense run 은 doc당 3~4 bit, 희소 tail 은 VInt ~1 byte/delta
  - Vortex 는 이 바이트를 단일 binary blob 으로만 봄 (Arrow 로 디코드 안 함)
```

phrase 매칭은 position을 이용한다. `search("langsmith engine")`는 doc 1에서 `langsmith`가 offset 0, `engine`이 offset 1이라 `0+1==1`로 인접하여 매치되지만, 그 사이에 다른 토큰이 끼는 doc 4에서는 매치되지 않는다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 한 번의 lookup은 dictionary 한 번 walk, offset table 한 번 읽기, byte-range 한 번 fetch로 끝나며 — payload scan도, nested-list 디코드도 없다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

## 결정 표 · Use-When / Avoid-When

이 표는 SmithDB의 설계 결정을 "이 패턴을 언제 채택할 만한가" 관점으로 정리한 것이다. 모두 보고된 설계 근거에 기반한다.

| 결정 | Use-When | Avoid-When |
| --- | --- | --- |
| object storage 백엔드 + stateless compute | self-hosted/multi-cloud 이식성이 필요하고 로컬 디스크 운영을 피하고 싶을 때 [src: introducing-smithdb] | ~100ms round-trip을 감당 못 하는 초저지연 단일-노드 워크로드 |
| byte-budgeted row group (32MB posting / 64MB term) | term frequency가 Zipfian으로 심하게 skew될 때 — fixed row count는 IO 크기의 나쁜 proxy [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | term 분포가 균일해 row 수가 곧 바이트 크기인 경우 |
| FST term dictionary | 소수 path가 수백만 row에 반복되거나, prefix/range/LIKE/fuzzy/regex walk가 필요할 때 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | 매 lookup 디코드를 감수해도 되는 정적 소규모 사전 |
| block-bitpacked delta postings | per-term 인코딩 제어와 저렴한 merge가 필요할 때 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | postings가 작아 인코딩 오버헤드가 이득을 못 넘길 때 |
| 인덱스를 core data와 sibling 파일로 분리 | positions가 대다수 바이트라 write path와 index merge를 디커플링하고 싶을 때 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | 인덱스가 작아 같은 파일에 둬도 무방할 때 |
| doc ID = Vortex row index | 인덱스가 데이터 파일 row 위치를 직접 가리켜 translation table을 없애고 싶을 때 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | Tantivy처럼 segment-local doc ID 재번호가 더 자연스러운 stack |
| Tantivy 직접 채택 | local disk + mmap, random I/O가 사실상 공짜인 환경 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage] | object storage 기반에 columnar 엔진(DataFusion/Vortex) push-down이 필요할 때 — SmithDB가 Tantivy를 직접 쓰지 않은 이유 |

## Failure Modes & Troubleshooting

SmithDB의 v1 인덱스는 교과서 inverted index를 거의 그대로 옮긴 것이었고, 스케일에서 세 가지 실패가 드러났다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 이들은 비슷한 시스템을 만들 때 그대로 경계해야 할 안티패턴이다.

- **per-term 인코딩 제어 부재.** Vortex가 컬럼 전체의 인코딩을 고르므로, `agent`·`langchain` 같은 흔한 토큰 하나가 청크 내 모든 term에 더 큰 bit width를 강제해 bitpacking이 나빠졌다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 증상: 캐시 거동 악화와 불필요하게 큰 read. 해결: per-term block-bitpacked delta로 전환해 각 term이 블록 단위로 자기 bit width를 고르게 함 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].
- **fixed-size row group이 term skew에 무지.** 고정 term 수로 배칭하니 고빈도 term 하나가 한 row group을 100MB(심하면 500MB+) compressed로 밀어붙였다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 증상: 쿼리 시 거대한 단일 object-store GET, merge 시 거대한 in-memory decode. 해결: byte-budgeted row group으로 worst-case GET과 메모리 풋프린트에 상한을 둠 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].
- **merge가 positions를 reshape해야 함.** 두 segment를 merge하려면 전체 positions `List<List<u32>>`를 디코드하고 inner list를 새 document 순서로 재배치하고 outer offset을 전부 재계산해야 했다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 바이트의 70%+가 positions인 인덱스에서 이것이 compaction 비용을 지배했다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 해결: opaque binary blob 인코딩으로 바꿔 Vortex가 read path에서 Arrow로 디코드하지 않게 함 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

운영 일반론으로, object storage 위에서 latency가 튀면 우선 "요청 수 × 요청당 바이트"를 의심하라 — 큰 postings/positions를 너무 일찍 fetch하는지 본다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. Vortex의 I/O 스케줄러는 인접 segment read를 1MB gap 안에서 합치고 16MB window까지 coalesce하므로, 순차 접근 패턴이 GET 수를 줄이는지 확인한다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. row group당 min/max/count zone이 있으면 query planner가 FST를 건드리기도 전에 대부분의 row group을 건너뛸 수 있다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

## Worked Example

다섯 개 trace를 그 텍스트로 인덱싱한 교과서 예시를 따라가 보자 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

```
doc 0: "langchain agents emit traces"
doc 1: "langsmith engine runs deep agents"
doc 2: "langchain deep agents workflow"
doc 3: "agents emit deep langsmith traces"
doc 4: "deep langsmith powers the engine"
```

인덱스는 term마다 한 엔트리를 두고, 그것을 언급한 document를 가리킨다.

```
term       posting list    positions
agents     [0,1,2,3]       0:[1] 1:[4] 2:[2] 3:[0]
deep       [1,2,3,4]       1:[3] 2:[1] 3:[2] 4:[0]
langsmith  [1,3,4]         1:[0] 3:[3] 4:[1]
engine     [1,4]           1:[1] 4:[4]
```

`search("deep agents")`는 `deep`의 posting `[1,2,3,4]`와 `agents`의 `[0,1,2,3]`을 교집합해 `[1,2,3]`을 얻는다 — payload scan 0회 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. phrase `search("langsmith engine")`는 position으로 인접성을 검사한다: doc 1은 `langsmith`@0, `engine`@1 → `0+1==1`이라 매치, doc 4는 `langsmith`@1, `engine`@4 사이에 `powers`·`the`가 끼어 불매치 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

이제 실제 SmithDB 경로로 확장해 본다. `search(inputs, "latency regression")`이 들어오면:

1. query planner가 각 row group의 min/max term zone으로 후보 row group을 prune한다 — 대부분은 predicate 범위에 아무것도 없어 즉시 제외된다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].
2. 살아남은 row group에서 FST를 walk해 `latency`와 `regression` 각 토큰의 `token\0` prefix scan을 수행, 그 토큰이 등장한 모든 path를 훑는다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].
3. `term_info` offset으로 `postings` byte-range를 직접 fetch해 두 posting을 교집합한다. phrase이므로 `positions` 컬럼도 열어 두 토큰이 인접한 document만 남긴다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].
4. 최종 doc ID는 곧 Vortex row index라서 translation table 없이 core data file로 바로 점프한다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

이 경로가 1MB+ 페이로드에 대해 full-text search P50 400ms / P99 870ms로 보고된 수치를 떠받친다(reported) [src: introducing-smithdb]. 인코딩 측면에서 FST의 위력은 cardinality에 달려 있다 — `term_key`(JSON path 546개)는 raw 88.8 MiB가 FST에서 3.8 KiB로, raw 대비 4 orders of magnitude, zstd 대비 ~4× 작아졌다(보고된 벤치) [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 고-cardinality `term_value`(1.41M unique)에서는 FST가 zstd보다 ~1.5× 크지만 FSST는 여전히 이긴다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]. 결정적 차이는 zstd가 **opaque**하여 매 lookup마다 블록 디컴프레션이 필요한 반면, FST는 *색인 자체*라 exact lookup·prefix/range scan·automaton walk가 압축 바이트에 대해 `O(|term|)` 비용으로 직접 돈다는 점이다 [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage].

## 근거 (Sources)
- [src: full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage]
- [src: introducing-smithdb]

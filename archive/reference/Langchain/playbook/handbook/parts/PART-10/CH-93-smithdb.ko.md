```json
{
  "id": "HB-93-smithdb",
  "title": "(부록) SmithDB: observability 데이터 레이어",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-10",
  "chapter": "CH-93",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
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

# (부록) SmithDB: observability 데이터 레이어

이 부록은 LangSmith가 agent observability 워크로드를 떠받치기 위해 새로 만든 데이터 레이어 SmithDB의 아키텍처 패턴을 정리한다. 핵심 질문은 단순하다. "왜 전통적인 observability 저장소로는 modern agent의 trace를 감당할 수 없는가?" agent가 길어지고(long-running) trace 한 건이 수백 개의 깊게 중첩된 span을 갖게 되면서, trace 데이터는 건수(volume)와 개별 payload 크기(size) 양쪽에서 폭발했다 [src: introducing-smithdb]. 이 부록은 그 데이터 문제를 정의하고, object-storage 기반 LSM이라는 해법의 구조를 패턴 수준에서 해부한다. 주의: 본문 수치는 모두 벤더가 보고한 결과(reported)이며, 정확한 API/스키마/CLI는 공식 docs 캐싱이 필요한 discovery-only 사항이다.

## 핵심 개념 (Mental Model)

전통적인 request/response observability는 span이 밀리초 단위로 시작·종료되는 것을 전제했다. 그러나 agent span은 훨씬 오래 열려 있다. 단일 run이 model completion, tool call, retry, background work, 다른 agent로의 handoff를 포함하며, start event가 end event보다 수 분에서 수 시간 먼저 도착하기도 한다 [src: introducing-smithdb]. 이 한 가지 사실이 데이터 모델 전체를 바꾼다. SmithDB의 1번 mental model은 **"run = 단일 immutable row가 아니라 event의 시퀀스(sequence of events)"**다 [src: introducing-smithdb]. 즉 한 run에 여러 event가 누적되고, query time에 이를 병합(merge)해 하나의 논리적 run으로 본다.

두 번째 mental model은 **object-storage 위의 LSM(log-structured merge tree)**이다. 쓰기를 메모리에 버퍼링하고, immutable sorted batch로 durable storage에 flush하며, segment들을 주기적으로 compaction한다. query 시점에는 여러 segment를 읽어 하나의 정렬된 stream으로 merge한다 [src: introducing-smithdb]. 로컬 디스크 대신 object storage를 durable layer로 쓰기 때문에 ingestion/query 서비스가 stateless가 되고, 로컬 디스크 관리·복잡한 sharding 없이 compute만 더해 scale-out할 수 있다 [src: introducing-smithdb].

세 번째 mental model은 **agent-native query 패턴**이다. random access(개별 run/trace 즉시 로드), interactive filtering(metadata·feedback·latency·error·tag·time), full-text search, JSON filtering, tree-aware query(root/child/임의 node), thread reconstruction(여러 trace에 걸친 대화 재구성), aggregation(cost·latency·token·evaluator score)을 모두 낮은 지연으로 지원해야 한다 [src: introducing-smithdb]. 전통적 store는 이 조합을 위해 설계되지 않았다는 것이 SmithDB의 출발점이다 [src: introducing-smithdb].

이 핸드북 맥락에서 SmithDB는 **trace를 어디에 어떻게 저장·질의하느냐의 플랫폼 운영(Part 10) 관심사**다. trace를 생성·streaming하는 런타임 메커니즘은 다른 파트(durable execution 정본 CH-11, streaming/DeltaChannel 정본 CH-12)가 다루고, eval 메커니즘은 Part 8이 정본이다. 본 부록은 그 산출물인 trace를 담는 저장 계층의 아키텍처만 패턴으로 본다.

## 아키텍처 다이어그램 (mermaid/ascii)

SmithDB는 고수준으로 object storage(durable trace data) + 작은 Postgres metastore(segment metadata) + stateless ingestion/query/compaction 서비스로 구성된다 [src: introducing-smithdb]. 더 세분하면 다섯 컴포넌트(ingestion, metastore, query, compaction, cluster manager)다 [src: introducing-smithdb].

```mermaid
flowchart TD
  W[Agent Runtime\nrun events: start/tool/retry/end] -->|trace writes| ING[Ingestion Service\nbatch per partition+time bucket\nwrite immutable files]
  ING -->|immutable segments| OBJ[(Object Storage\ndurable source of truth)]
  ING -->|segment metadata| META[(Postgres Metastore\nlocation, time bounds,\nrow counts, delete/upgrade vectors)]
  ING -. fresh data on local SSD/mem .- Q

  Q[Query Service\ncustom plans w/ run semantics\nSSD + memory cache] --> OBJ
  Q --> META
  CMP[Compaction Service\nwrite-opt -> query-opt\napply deletes/TTL/index merge] --> OBJ
  CMP --> META
  CM[Cluster Manager\nslice keyspace -> stable nodes\nsticky routing] -. assigns key ranges .- Q
  CM -. assigns key ranges .- ING

  UI[LangSmith UI / Agents] -->|random access, filters,\nFTS, JSON, tree, threads, agg| Q
```

읽기 흐름의 핵심은 두 가지다. (1) query planner는 durable object storage뿐 아니라, 방금 데이터를 쓴 ingestion node가 아직 온라인이면 그 node의 로컬 SSD/memory cache에서 직접 읽어 leading-edge query에서 작은 파일 수십 개를 object storage에서 되읽는 비용을 피한다 [src: introducing-smithdb]. (2) cluster manager는 keyspace를 slice로 나눠 안정적인 node 집합에 할당하고, router가 관련 요청을 같은 node/replica로 보내 cache hit 확률을 높인다 [src: introducing-smithdb].

## 코드 워크스루 (annotated)

주의: SmithDB의 정확한 쿼리 API·스키마·flag는 소스 기사에 시그니처가 없으므로 아래는 **개념을 보여주는 의사코드(pseudocode)**다. 정확한 시그니처는 공식 docs 캐싱 필요(discovery-only).

아래 의사코드는 "run = event의 시퀀스" 모델에서 query time에 event를 병합하는 개념을 보여준다. 이 fanout·merge 패턴 자체는 기사에 명시된 설계다 [src: introducing-smithdb].

```text
function load_run(run_id):
    # 한 run은 여러 event 파일에 흩어져 있을 수 있다
    events = []
    for segment in metastore.segments_for(run_id):     # delete/upgrade vector 포함
        if segment.writer_online:                       # fresh data 우선
            events += read_from_ingestion_node(segment)  # 로컬 SSD/mem cache
        else:
            events += read_from_object_storage(segment)
    # event를 시간/타입 기준으로 병합해 하나의 논리적 run으로 환원
    return merge_events(apply_vectors(events))
```

"Top K newest" query에 대한 progressive querying은 naive plan과 결정적으로 다르다. naive plan은 모든 candidate 파일을 찾아 다 열고 sort-merge·dedupe한 뒤에야 limit을 적용한다 [src: introducing-smithdb]. SmithDB는 시간을 거꾸로 걸으며 가장 새로운 segment 위에 bounded time window를 만들고, 정확성이 허용하는 즉시 멈춘다 [src: introducing-smithdb].

```text
function newest_runs(tenant, project, k):
    window = []
    # 최신 segment부터 시간 역순으로 bounded slice만 연다
    for segment in metastore.segments_desc(tenant, project):
        window.append(open(segment))
        rows = stream_merge_dedupe(window)        # 정렬된 stream으로 병합
        if rows.count_complete() >= k:            # correctness가 허용하면
            return rows.take(k)                   # 즉시 중단 (전수 스캔 회피)
    return rows.take(k)
```

large field에 대한 late materialization은 list/filter query를 가볍게 유지하는 핵심이다. core row는 large-field 파일에 대한 pointer만 갖고, query engine은 실제로 그 필드를 projection할 때만 payload를 가져온다 [src: introducing-smithdb].

```text
function list_runs(filter):
    core_rows = scan_core(filter)         # 작은 core 필드만 스캔
    if filter.projects_large_fields():    # 사용자가 run을 열거나 큰 필드를 요청할 때만
        for row in core_rows:
            row.payload = fetch(row.large_field_ptr)   # MB 단위 JSON을 그때 가져옴
    return core_rows
```

full-text search·JSON filtering은 object storage에 최적화된 custom inverted index로 처리한다. term을 row group으로 정렬하고 각 row group이 min/max term zone을 기록해, exact/prefix term query가 postings byte를 가져오기 전에 row group을 pruning한다 [src: introducing-smithdb]. postings/positions는 term dictionary와 분리해 chunk로 저장하므로 흔한 term이 거대한 in-memory 할당이나 거대한 object-store range read를 강요하지 않는다 [src: introducing-smithdb].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use-When (이 패턴이 맞다) | Avoid-When (다른 선택) |
| --- | --- | --- |
| object-storage backed LSM | trace가 volume·size 양쪽으로 폭발하고, self-host/multi-cloud로 데이터 거주지를 옮겨야 할 때 [src: introducing-smithdb] | 데이터가 작고 단일 노드 RDB로 충분하며 저지연 무차별 update가 잦을 때 |
| event-as-sequence (run=events) | span이 오래 열려 있고 start/end가 분·시간 단위로 벌어지는 long-running agent [src: introducing-smithdb] | span이 ms 내 종료되는 전통 request/response — 단일 row가 더 단순 |
| late materialization | list/filter는 자주, large payload 열람은 가끔일 때 [src: introducing-smithdb] | 거의 모든 query가 full payload를 projection해 분리 비용만 늘 때 |
| progressive "Top K" query | "최신 run N개" 류 leading-edge 조회가 지배적일 때 [src: introducing-smithdb] | 전 구간 무작위 분포 집계가 주력이라 bounded window 이득이 없을 때 |
| delete/upgrade vector | retention이 비균일하고 immutable 파일에 mutation을 싸게 반영해야 할 때 [src: introducing-smithdb] | 즉각적·동기적 물리 삭제가 규제상 필수일 때(설계 재검토 필요) |
| sticky routing + cluster manager | 반복 query의 cache 재사용이 성능을 좌우할 때 [src: introducing-smithdb] | 노드 수가 적어 라우팅 stickiness 이득이 운영 복잡도보다 작을 때 |

이 표는 패턴 선택 가이드이지 normative API 계약이 아니다. SmithDB 채택 여부 자체는 LangSmith 플랫폼 운영 영역이며, 본 핸드북의 자체 trace 정책(예: PII/redaction)은 Part 10의 다른 챕터와 도메인 계약이 정본이다.

## Failure Modes & Troubleshooting

- **작은 파일 폭증(small-file explosion).** ingestion은 write latency를 최적화하느라 작은 immutable segment를 많이 만든다. 이를 영원히 그대로 query하면 file-open overhead와 dedupe 비용이 누적된다 [src: introducing-smithdb]. 완화는 time-tiered compaction: 최근 데이터는 end event를 더 받을 가능성이 높아 너무 일찍 큰 파일로 합치면 write amplification만 키우고, 오래된 안정 데이터는 큰 파일로 collapse해 반복 스캔을 싸게 만든다 [src: introducing-smithdb].
- **leading-edge query에서 fresh 데이터 누락 체감.** durable truth는 object storage지만 가장 신선한 데이터는 아직 writer node에 있을 수 있다. writer가 offline이면 object storage에서 작은 파일 다수를 되읽어 지연이 튄다. segment가 기록한 writer server identifier로 online writer를 직접 스캔하는 경로가 이를 막는다 [src: introducing-smithdb].
- **full-text/JSON query의 I/O 폭발.** 로컬 디스크 가정(싼 seek, 많은 작은 read)을 object storage에 그대로 옮기면 불필요한 요청마다 latency가 붙고, postings/positions를 너무 일찍 가져오면 query를 지배한다 [src: introducing-smithdb]. row-group min/max term zone pruning과 postings/positions chunk 분리가 builder memory와 query-time I/O를 함께 bound한다 [src: introducing-smithdb].
- **mutation(delete/upgrade)이 느리거나 비싸 보임.** 모든 delete마다 immutable 파일을 동기 재작성하면 확장성이 무너진다. SmithDB는 기본적으로 metastore의 deletion/upgrade vector로 처리하고 실제 재작성은 compaction에서 일어난다 [src: introducing-smithdb]. 즉시 물리 삭제를 기대하면 동작 모델을 오해한 것이다.
- **hot node·cache miss.** 관련 요청이 흩어지면 cache 재사용이 깨진다. cluster manager가 slice를 안정 노드에 할당해 sticky routing을 주고, 노드가 합류/이탈/과부하될 때 durable segment metadata를 바꾸지 않고 slice만 이동해 adaptive balancing을 한다 [src: introducing-smithdb].

벤치마크 수치(예: trace tree load P50 92ms/P99 595ms, 핵심 경험 up to 12x 개선)는 모두 벤더가 보고한 결과(reported)이며 환경 의존적이다 [src: introducing-smithdb]. 진단 시 절대 수치보다 워크로드별 상대 패턴(어떤 query가 느려졌나)을 본다.

## Worked Example

배경: 한 background agent fleet이 한 번에 대량의 trace를 쏟아낸다. 운영자는 "방금 들어온 실패 run 상위 50개"를 초 단위로 보고 싶다. 이는 Cogent가 "분이 아니라 초 안에 trace를 본다"고 보고한 시나리오와 같은 모양이다 [src: introducing-smithdb].

1. **쓰기.** agent들의 run start event가 먼저 도착하고, tool call·retry event가 이어지며, 일부 end event는 수 분 뒤 온다. ingestion은 partition+time bucket으로 batch해 immutable 파일을 쓰고, metastore에 location·time bounds·row count·writer id를 기록한다 [src: introducing-smithdb].
2. **leading-edge 조회.** 운영자가 "newest 50 errored runs"를 요청한다. progressive querying이 최신 segment부터 시간 역순으로 bounded window를 만들고, 충분한 행이 모이면 전수 정렬 없이 멈춘다 [src: introducing-smithdb].
3. **fresh 우선.** 가장 최근 event 일부는 아직 online writer node의 SSD/mem cache에 있으므로 query planner가 그 node에서 직접 스캔해 object storage의 작은 파일 다수 되읽기를 피한다 [src: introducing-smithdb].
4. **가벼운 목록.** 결과 50개는 core 필드(latency·error·tag)만 들고 온다. large payload(tool 입력/출력 JSON)는 late materialization으로 운영자가 특정 run을 열 때만 pointer를 따라 가져온다 [src: introducing-smithdb].
5. **검색·필터.** 운영자가 입력에서 특정 phrase를 full-text search하면 inverted index가 row-group min/max zone으로 pruning한 뒤 필요한 postings만 가져온다. user metadata는 JSON key-path filtering으로 좁힌다 [src: introducing-smithdb].
6. **thread 재구성·집계.** 같은 대화에 속한 여러 trace를 thread로 재구성하고, cost·token·evaluator score를 filter별로 aggregation한다 [src: introducing-smithdb].
7. **운영 안정성.** 반복 조회는 sticky routing 덕에 같은 node로 가 cache를 재사용하고, fleet 부하가 출렁이면 cluster manager가 slice를 옮겨 균형을 맞춘다 [src: introducing-smithdb].

결과적으로 "최신 실패 run을 초 단위로 본다"는 경험은 단일 트릭이 아니라 progressive querying + fresh-node read + late materialization + index pruning + sticky routing의 합으로 나온다. 이 핸드북의 자체 운영에서 SmithDB를 채택할지는 별개 결정이지만, 위 패턴들은 어떤 agent observability 데이터 레이어를 평가할 때도 체크리스트로 쓸 수 있다.

## 근거 (Sources)

- [src: introducing-smithdb] — "We built SmithDB, the data layer for agent observability" (LangChain blog, 2026-05-13). agent trace의 volume/size 폭발, agent-native query 패턴, object-storage backed LSM 3+5 컴포넌트 구조, progressive querying, fresh-node read, run=event-sequence, time-tiered compaction, delete/upgrade vector, late materialization, FTS/JSON inverted index, cluster manager/sticky routing, 보고된 벤치마크 수치의 출처. 블로그는 아키텍처/패턴 증거이며 normative API가 아니다 — 정확한 시그니처·스키마·CLI는 공식 docs 캐싱 필요(discovery-only).

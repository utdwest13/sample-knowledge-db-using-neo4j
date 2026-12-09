// Neo4j Browser(http://localhost:7474)에서 바로 실행해 볼 수 있는 질의 모음

// 1. 전체 지식 그래프 보기
MATCH (c:Concept)-[r]->(o:Concept) RETURN c, r, o;

// 2. 특정 개념 주변 2단계 이웃 탐색
MATCH p = (c:Concept {id: 'neo4j'})-[*1..2]-(:Concept) RETURN p;

// 3. 어떤 개념을 이해하기 위한 선행 지식 경로 (REQUIRES 체인)
MATCH p = (c:Concept {id: 'cypher'})-[:REQUIRES*]->(pre:Concept) RETURN p;

// 4. 두 개념이 어떻게 연결되는지 (최단 경로)
MATCH p = shortestPath((a:Concept {id: 'graphrag'})-[*]-(b:Concept {id: 'sql'})) RETURN p;

// 5. 키워드 전문 검색
CALL db.index.fulltext.queryNodes('concept_text', '그래프') YIELD node, score
RETURN node.id, node.name, score ORDER BY score DESC;

// 6. 태그별 개념 수
MATCH (t:Tag)<-[:TAGGED]-(c:Concept) RETURN t.name AS tag, count(c) AS concepts ORDER BY concepts DESC;

// 7. 연결이 가장 많은 핵심 개념
MATCH (c:Concept) RETURN c.name, COUNT { (c)--(:Concept) } AS degree ORDER BY degree DESC LIMIT 10;

// 8. 고립된 개념 (다른 개념과 연결이 없는 것 → 연결을 보강할 후보)
MATCH (c:Concept) WHERE NOT (c)--(:Concept) RETURN c.id, c.name;

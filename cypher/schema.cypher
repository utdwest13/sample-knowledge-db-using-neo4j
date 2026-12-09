// 지식 그래프 스키마: 제약조건 & 인덱스 (여러 번 실행해도 안전)

CREATE CONSTRAINT concept_id IF NOT EXISTS
FOR (c:Concept) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT tag_name IF NOT EXISTS
FOR (t:Tag) REQUIRE t.name IS UNIQUE;

CREATE CONSTRAINT domain_name IF NOT EXISTS
FOR (d:Domain) REQUIRE d.name IS UNIQUE;

CREATE CONSTRAINT source_url IF NOT EXISTS
FOR (s:Source) REQUIRE s.url IS UNIQUE;

// 이름/설명 전문 검색용 인덱스
CREATE FULLTEXT INDEX concept_text IF NOT EXISTS
FOR (c:Concept) ON EACH [c.name, c.description, c.notes];

// 스키마 예시: 개인정보 보호법 제28조의2 (docs/knowledge-schema.md)
// 조문은 기억으로 옮긴 것이므로 실제 사용 전 국가법령정보센터 원문으로 확인할 것.
// 출처 노드의 text_status: 확인됨(공식 원문과 대조) / 미확인(기억으로 옮김) / 미수집(원문 없음)
// 모든 노드에 example: 'pipa-28-2' 를 붙여 두었으므로 아래로 지울 수 있다.
//   MATCH (n {example:'pipa-28-2'}) DETACH DELETE n;

// ── 법령 구조 ─────────────────────────────────────────────
MERGE (law:Source:Law {id:'PIPA'}) SET law.display = '개인정보 보호법', law.example = 'pipa-28-2'
MERGE (a28:Source:Article {id:'PIPA-28-2'}) SET a28.display = '제28조의2 (가명정보의 처리 등)', a28.example = 'pipa-28-2', a28.text_status = '미수집'
MERGE (p1:Source:Paragraph {id:'PIPA-28-2-1'}) SET p1.display = '제28조의2 제1항', p1.example = 'pipa-28-2', p1.text_status = '미확인',
  p1.text = '개인정보처리자는 통계작성, 과학적 연구, 공익적 기록보존 등을 위하여 정보주체의 동의 없이 가명정보를 처리할 수 있다.'
MERGE (p2:Source:Paragraph {id:'PIPA-28-2-2'}) SET p2.display = '제28조의2 제2항', p2.example = 'pipa-28-2', p2.text_status = '미확인',
  p2.text = '개인정보처리자는 제1항에 따라 가명정보를 제3자에게 제공하는 경우에는 특정 개인을 알아보기 위하여 사용될 수 있는 정보를 포함해서는 아니 된다.'
MERGE (a15:Source:Article {id:'PIPA-15'}) SET a15.display = '제15조 (개인정보의 수집·이용)', a15.example = 'pipa-28-2', a15.text_status = '미수집'
MERGE (i2_2:Source:Item {id:'PIPA-2-2'}) SET i2_2.display = '제2조 제2호 (처리)', i2_2.example = 'pipa-28-2', i2_2.text_status = '미수집'
MERGE (i2_5:Source:Item {id:'PIPA-2-5'}) SET i2_5.display = '제2조 제5호 (개인정보처리자)', i2_5.example = 'pipa-28-2', i2_5.text_status = '미수집'
MERGE (i2_8:Source:Item {id:'PIPA-2-8'}) SET i2_8.display = '제2조 제8호 (과학적 연구)', i2_8.example = 'pipa-28-2', i2_8.text_status = '미수집'
MERGE (a28)-[:PART_OF]->(law)
MERGE (a15)-[:PART_OF]->(law)
MERGE (i2_2)-[:PART_OF]->(law)
MERGE (i2_5)-[:PART_OF]->(law)
MERGE (i2_8)-[:PART_OF]->(law)
MERGE (p1)-[:PART_OF]->(a28)
MERGE (p2)-[:PART_OF]->(a28)
MERGE (p2)-[:REFERS_TO]->(p1)

// ── 개념 (Class) ──────────────────────────────────────────
MERGE (agent:Class:Agent {id:'K-0101'}) SET agent.example = 'pipa-28-2'   // 개인정보처리자
MERGE (third:Class:Agent {id:'K-0102'}) SET third.example = 'pipa-28-2'   // 제3자
MERGE (hosp:Class:Agent {id:'K-0103'}) SET hosp.example = 'pipa-28-2'   // 병원
MERGE (extlab:Class:Agent {id:'K-0104'}) SET extlab.example = 'pipa-28-2'   // 외부 연구기관
MERGE (proc:Class:Action {id:'K-0201'}) SET proc.example = 'pipa-28-2', proc.open_list = true   // 처리 (원문 '그 밖에 이와 유사한 행위': 열린 목록)
MERGE (prov:Class:Action {id:'K-0202'}) SET prov.example = 'pipa-28-2'   // 제공
MERGE (pinfo:Class:Object {id:'K-0105'}) SET pinfo.example = 'pipa-28-2'   // 가명정보
MERGE (idinfo:Class:Object {id:'K-0106'}) SET idinfo.example = 'pipa-28-2'   // 식별가능정보
MERGE (pur:Class:Purpose {id:'K-0299'}) SET pur.example = 'pipa-28-2',   // 가명정보 처리 허용 목적
  pur.open_list = true   // 원문 '등': 목록이 닫혀 있지 않음
MERGE (stat:Class:Purpose {id:'K-0300'}) SET stat.example = 'pipa-28-2'   // 통계작성
MERGE (sci:Class:Purpose {id:'K-0301'}) SET sci.example = 'pipa-28-2'   // 과학적 연구
MERGE (arch:Class:Purpose {id:'K-0302'}) SET arch.example = 'pipa-28-2'   // 공익적 기록보존

MERGE (hosp)-[:IS_A]->(agent)
MERGE (extlab)-[:IS_A]->(third)
MERGE (prov)-[:IS_A {source_id:'PIPA-2-2'}]->(proc)   // 제2조 제2호의 나열에서 추출
MERGE (stat)-[:IS_A]->(pur)
MERGE (sci)-[:IS_A]->(pur)
MERGE (arch)-[:IS_A]->(pur)
MERGE (proc)-[:DEFINED_IN]->(i2_2)
MERGE (agent)-[:DEFINED_IN]->(i2_5)
MERGE (sci)-[:DEFINED_IN]->(i2_8)

// ── 용어 (Term) ───────────────────────────────────────────
// Term은 자기 ID를 갖고, 어느 Class를 가리키는지는 DESCRIBES 관계로만 표현한다.
// (아래 목록의 cls는 연결할 때만 쓰고 Term 속성으로 저장하지 않는다)
WITH 1 AS _
UNWIND [
  {id:'T-0001', text:'개인정보처리자', lang:'ko', type:'preferred', cls:'K-0101'},
  {id:'T-0002', text:'제3자', lang:'ko', type:'preferred', cls:'K-0102'},
  {id:'T-0003', text:'병원', lang:'ko', type:'preferred', cls:'K-0103'},
  {id:'T-0004', text:'의료기관', lang:'ko', type:'synonym', cls:'K-0103'},
  {id:'T-0005', text:'외부 연구기관', lang:'ko', type:'preferred', cls:'K-0104'},
  {id:'T-0006', text:'처리', lang:'ko', type:'preferred', cls:'K-0201'},
  {id:'T-0007', text:'제공', lang:'ko', type:'preferred', cls:'K-0202'},
  {id:'T-0008', text:'가명정보', lang:'ko', type:'preferred', cls:'K-0105'},
  {id:'T-0009', text:'pseudonymized information', lang:'en', type:'synonym', cls:'K-0105'},
  {id:'T-0010', text:'특정 개인을 알아보기 위하여 사용될 수 있는 정보', lang:'ko', type:'synonym', cls:'K-0106'},
  {id:'T-0011', text:'식별가능정보', lang:'ko', type:'preferred', cls:'K-0106'},
  {id:'T-0012', text:'통계작성', lang:'ko', type:'preferred', cls:'K-0300'},
  {id:'T-0013', text:'통계 목적', lang:'ko', type:'synonym', cls:'K-0300'},
  {id:'T-0014', text:'과학적 연구', lang:'ko', type:'preferred', cls:'K-0301'},
  {id:'T-0015', text:'연구 목적', lang:'ko', type:'synonym', cls:'K-0301'},
  {id:'T-0016', text:'공익적 기록보존', lang:'ko', type:'preferred', cls:'K-0302'},
  {id:'T-0017', text:'가명정보 처리 허용 목적', lang:'ko', type:'preferred', cls:'K-0299'}
] AS t
MATCH (c:Class {id: t.cls})
MERGE (term:Term {id: t.id})
SET term.text = t.text, term.lang = t.lang, term.type = t.type, term.example = 'pipa-28-2'
MERGE (term)-[:DESCRIBES]->(c);

// ── 규칙 (Rule) ───────────────────────────────────────────
// 행위는 Rule에 직접 붙이지 않고 RuleAction 노드를 거친다 (docs/knowledge-schema.md 5.3).
//   (Rule)-[:ACTION {order}]->(RuleAction)-[:ACTION_TYPE]->(Class:Action), (RuleAction)-[:OBJECT]->(Class)
MATCH (agent:Class {id:'K-0101'}), (third:Class {id:'K-0102'}),
      (proc:Class {id:'K-0201'}), (prov:Class {id:'K-0202'}),
      (pinfo:Class {id:'K-0105'}), (idinfo:Class {id:'K-0106'}),
      (stat:Class {id:'K-0300'}), (sci:Class {id:'K-0301'}), (arch:Class {id:'K-0302'}),
      (p1:Paragraph {id:'PIPA-28-2-1'}), (p2:Paragraph {id:'PIPA-28-2-2'}), (a15:Article {id:'PIPA-15'})

// 동의 원칙 (제15조 등을 단순화한 것. 실제로는 제15조를 따로 분해해야 함)
MERGE (r10:Rule {id:'R-0010'}) SET r10.example = 'pipa-28-2', r10.modality = '의무',
  r10.display = 'R-0010 동의 원칙 (단순화)',
  r10.text = '개인정보를 처리하려면 정보주체의 동의를 받아야 한다 (제15조 등 단순화)', r10.status = '초안'
MERGE (r10)-[:SUBJECT]->(agent)
MERGE (s10:RuleAction {id:'R-0010-A1'}) SET s10.example = 'pipa-28-2', s10.display = '개인정보를 처리'
MERGE (r10)-[:ACTION {order:1}]->(s10)
MERGE (s10)-[:ACTION_TYPE]->(proc)
MERGE (r10)-[:DERIVED_FROM]->(a15)

// 제1항: 허용
MERGE (r42:Rule {id:'R-0042'}) SET r42.example = 'pipa-28-2', r42.modality = '허용',
  r42.display = 'R-0042 가명정보 처리 허용',
  r42.predicate_text = '처리할 수 있다',
  r42.text = '개인정보처리자는 통계작성·과학적 연구·공익적 기록보존 등을 위하여 동의 없이 가명정보를 처리할 수 있다',
  r42.status = '초안'
MERGE (r42)-[:SUBJECT]->(agent)
MERGE (s42:RuleAction {id:'R-0042-A1'}) SET s42.example = 'pipa-28-2', s42.display = '가명정보를 처리'
MERGE (r42)-[:ACTION {order:1}]->(s42)
MERGE (s42)-[:ACTION_TYPE]->(proc)
MERGE (s42)-[:OBJECT]->(pinfo)
MERGE (r42)-[:PURPOSE]->(stat)
MERGE (r42)-[:PURPOSE]->(sci)
MERGE (r42)-[:PURPOSE]->(arch)
MERGE (r42)-[:EXCEPTION_TO]->(r10)
MERGE (r42)-[:DERIVED_FROM]->(p1)

// 제2항: 금지
MERGE (r43:Rule {id:'R-0043'}) SET r43.example = 'pipa-28-2', r43.modality = '금지',
  r43.display = 'R-0043 제3자 제공 시 식별가능정보 포함 금지',
  r43.predicate_text = '포함해서는 아니 된다',
  r43.text = '가명정보를 제3자에게 제공할 때 특정 개인을 알아보기 위하여 사용될 수 있는 정보를 포함해서는 안 된다',
  r43.status = '초안'
MERGE (r43)-[:SUBJECT]->(agent)
MERGE (s43:RuleAction {id:'R-0043-A1'}) SET s43.example = 'pipa-28-2', s43.display = '특정 개인을 알아보기 위하여 사용될 수 있는 정보를 포함하여 제공'
MERGE (r43)-[:ACTION {order:1}]->(s43)
MERGE (s43)-[:ACTION_TYPE]->(prov)
MERGE (s43)-[:OBJECT]->(idinfo)
MERGE (r43)-[:DERIVED_FROM]->(p2)
MERGE (c1:RuleCondition {id:'R-0043-C1'}) SET c1.example = 'pipa-28-2',
  c1.attribute = '수령자', c1.operator = 'IS_A', c1.display = '수령자 IS_A 제3자'
MERGE (r43)-[:CONDITION]->(c1)
MERGE (c1)-[:VALUE]->(third);

// ── display 자동 생성 ─────────────────────────────────────
// Class의 display는 직접 쓰지 않고, 원문 언어의 대표 Term에서 복사한다 (docs/knowledge-schema.md 3.3).
// 법령은 원문이 한국어이므로 lang:'ko'.
// 이 예시의 Class만 대상으로 한다. 범위를 두지 않으면 원문이 영어인 다른 분야 Class의 display까지 한국어로 덮어쓴다.
MATCH (t:Term {type:'preferred', lang:'ko'})-[:DESCRIBES]->(c:Class {example:'pipa-28-2'})
SET c.display = t.text;

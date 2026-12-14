"""Only common public material. Never imports fixtures, other submissions or an answer key."""
from language import SPECS,emit,FORMATS
import json

COMMON="""너는 건축 형상을 만드는 설계자다. 사용자의 규칙이 새 입력 치수에도 유지되는 편집 가능한 명령 문서를 한 번만 작성한다.
길이 mm, 각도 도, 오른손 좌표계, 위쪽 +Z. 좌표와 방향은 [x,y,z]다. 입력은 이미 정의되어 있고 이후 바뀐다. 입력값을 현재 숫자로 치환하지 마라. 원문에 없는 설계 제한을 만들지 마라.
각 명령은 고유한 이름을 한 번 정의한다. ASCII 영문자로 시작하는 영문·숫자·밑줄 1~32자. 대소문자 구별. 입력 이름 재정의 금지. 보호 객체 u는 별도로 유지되므로 정의·참조 금지. 요청한 출력 이름 자체를 입체 결과 명령의 이름으로 써라. 별도 출력 선언이나 단순 별칭은 없다.
앞서 정의한 이름과 입력만 참조. 명령 하나에 연산 하나. 벡터 성분은 수치 리터럴 또는 수치 참조만 쓴다. 중첩 연산, 숫자와 이름 사이의 암시적 곱, 참조에 직접 붙인 음수 부호 금지. 필요한 중간 계산은 각각 새 이름으로 분리한다.
허용 연산과 인수 역할 전부
+ - * / (left,right) 수치 사칙. sin cos (angle) 도 단위.
> >= < <= (left,right) 수치 제약. 조건마다 별도 이름으로 정의한다. 전부 참이어야 유효하다. 명시된 거부 조건은 반드시 이 비교 연산으로 선언한다. 다른 조건을 임의로 보태지 않는다.
rect(origin,width,depth) XY 평면의 좌하단 XYZ와 +X 길이, +Y 길이로 닫힌 단면.
circle(center,normal,radius) 중심 XYZ, 평면 법선 벡터, 반경으로 원 단면.
extrude(profile,vector) 닫힌 단면을 벡터만큼 돌출한 입체.
revolve(profile,center,axis,angle) 단면을 축 위의 점, 축 방향 벡터, 각도로 회전 생성한 입체.
loft(bottom,top) 아래와 위 두 단면을 직선으로 연결한 입체.
cut(base,tool) 바탕 입체에서 도구 입체를 뺀다. union(left,right)와 intersect(left,right)는 두 입체의 합집합과 교집합.
translate(shape,vector) 입체 이동. rotate(shape,center,axis,angle) 입체를 축 위의 점과 축 방향 기준으로 회전. 회전은 오른손 규칙.
입력을 다시 출력하지 않는다. 단면과 입체는 구분한다. 최종 출력 각각은 유효하고 닫힌 단일 입체. 최대 64명령. 설명, 주석, 마크다운 없이 지정한 문서만 출력한다."""
FORMAT={
'F1':"""문서는 JSON 배열 하나다. 각 원소는 [이름,[연산,인수1,인수2,...]] 배열이다. 인수는 위 역할 순서다. 이름과 연산은 문자열, 참조는 "@이름" 문자열이다. 숫자는 JSON 수다.""",
'F2':"""문서는 JSON 배열 하나다. 각 원소는 {"id":이름,"op":연산,인수역할명:값,...} 객체다. 위 명세의 영문 인수 역할을 정확히 필드명으로 쓴다. 이름과 연산은 문자열, 참조는 "@이름" 문자열이다. 숫자는 JSON 수다.""",
'F3':"""한 줄에 한 명령만 쓴다. 이름 = 연산(인수1,인수2,...) 형식이다. 사칙과 비교는 이름 = 왼쪽 연산자 오른쪽 형식이다. 인수는 위 역할 순서다. 참조는 이름 그대로, 숫자는 JSON 수다. 따옴표, @, 세미콜론을 쓰지 않는다."""}
EXAMPLE=[
 ['rise',['*','@t',3]],['valid',['>=','@t',45]],
 ['rim',['circle',[20,10,0],[0,0,1],25]],
 ['v',['extrude','@rim',[0,0,'@rise']]]]


def public(fmt):
    return COMMON+'\n'+FORMAT[fmt]+'\n독립 문법 예시. 입력 t, 출력 v인 별도 사례다. 이 예시의 값과 제약을 답에 복사하지 않는다.\n'+emit(fmt,EXAMPLE)


def prompt(fmt,task,guide=None):
    description=task['request']+'\n이미 정의한 입력 '+json.dumps(task['inputs'],separators=(',',':'))+'\n최종 입체 이름 '+', '.join(task['outputs'])
    if guide:
        description+='\n아래 작성자가 정한 연산 순서를 해당 형식으로 옮겨라.\n'+guide
    return [{'role':'system','content':public(fmt)},{'role':'user','content':description}]


def reading_prompt(fmt,task):
    return [{'role':'system','content':public(fmt)+'\n이번에는 설계 작성 대신 아래의 올바른 문서를 읽기만 한다. 질문에 지정한 답 JSON만 출력한다.'},
            {'role':'user','content':'입력 '+json.dumps(task['inputs'])+'\n'+emit(fmt,task['commands'])+'\n'+task['question']}]

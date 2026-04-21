import dotenv   # dotenv는 환경 변수를 로드하는 라이브러리

dotenv.load_dotenv()    # .env 파일에 저장된 환경 변수를 로드
import asyncio  # asyncio는 비동기 프로그래밍을 위한 라이브러리
import streamlit as st
from agents import (
    Agent,
    Runner,
    SQLiteSession,
    handoff,
    function_tool,
)


# =========================================================================
# 1. 메뉴 데이터 (Menu Agent가 참고할 정보)
# =========================================================================

MENU_DATA = """
=== 우리 레스토랑 메뉴 ===

[파스타]
- 까르보나라 (18,000원) - 베이컨, 계란, 파마산 치즈, 후추
  * 알레르기: 계란, 유제품, 글루텐
- 토마토 파스타 (16,000원) - 토마토, 바질, 올리브오일 (채식 가능)
  * 알레르기: 글루텐
- 해물 오일 파스타 (22,000원) - 새우, 오징어, 홍합, 마늘
  * 알레르기: 갑각류, 연체동물, 글루텐

[피자]
- 마르게리타 피자 (19,000원) - 토마토, 모짜렐라, 바질 (채식 가능)
  * 알레르기: 유제품, 글루텐
- 페퍼로니 피자 (21,000원) - 페퍼로니, 모짜렐라, 토마토소스
  * 알레르기: 유제품, 글루텐
- 고르곤졸라 피자 (23,000원) - 고르곤졸라 치즈, 꿀, 호두 (채식 가능)
  * 알레르기: 유제품, 글루텐, 견과류

[스테이크]
- 립아이 스테이크 (45,000원) - 호주산 와규 200g, 구운 야채
- 안심 스테이크 (52,000원) - 한우 안심 180g, 감자 퓨레

[샐러드]
- 시저 샐러드 (14,000원) - 로메인, 파마산, 크루통, 시저드레싱
  * 알레르기: 유제품, 글루텐, 계란
- 카프레제 샐러드 (15,000원) - 토마토, 모짜렐라, 바질 (채식 가능)
  * 알레르기: 유제품

[음료]
- 하우스 와인 (글라스 8,000원 / 병 35,000원)
- 맥주 (7,000원)
- 탄산수 (4,000원)
- 커피 (5,000원)

=== 영업 정보 ===
- 영업시간: 매일 11:30 ~ 22:00 (라스트오더 21:00)
- 위치: 서울시 강남구 테헤란로 123
- 테이블 수: 총 20개 (2인석 10개, 4인석 8개, 6인석 2개)
"""


# =========================================================================
# 2. 메모리 데이터 저장소 (간단히 session_state에 저장)
# =========================================================================

if "orders" not in st.session_state:
    st.session_state["orders"] = []

if "reservations" not in st.session_state:
    st.session_state["reservations"] = []


# =========================================================================
# 3. Tools - Order Agent와 Reservation Agent가 사용할 함수들
# =========================================================================

@function_tool
def place_order(items: list[str], table_number: int) -> str:
    """고객의 주문을 접수합니다.

    Args:
        items: 주문할 메뉴 이름 리스트 (예: ["까르보나라", "마르게리타 피자"])
        table_number: 테이블 번호
    """
    order = {
        "id": len(st.session_state["orders"]) + 1,
        "items": items,
        "table": table_number,
    }
    st.session_state["orders"].append(order)
    return f"✅ 주문 접수 완료! 주문번호: {order['id']}, 테이블: {table_number}번, 메뉴: {', '.join(items)}"


@function_tool
def make_reservation(
    name: str, phone: str, date: str, time: str, party_size: int
) -> str:
    """테이블 예약을 접수합니다.

    Args:
        name: 예약자 이름
        phone: 연락처
        date: 예약 날짜 (예: "2026-04-25")
        time: 예약 시간 (예: "19:00")
        party_size: 인원수
    """
    reservation = {
        "id": len(st.session_state["reservations"]) + 1,
        "name": name,
        "phone": phone,
        "date": date,
        "time": time,
        "party_size": party_size,
    }
    st.session_state["reservations"].append(reservation)
    return (
        f"✅ 예약 접수 완료! 예약번호: {reservation['id']}, "
        f"{name}님 {date} {time} {party_size}명 예약되었습니다. "
        f"연락처: {phone}"
    )


# =========================================================================
# 4. 전문 에이전트 3개 + Triage Agent 정의
#    Agent들을 session_state에 저장 (니꼬쌤 패턴 - 매번 생성하지 않음)
# =========================================================================

if "agents_initialized" not in st.session_state:

    # Menu Agent: 메뉴 / 재료 / 알레르기 질문 담당
    menu_agent = Agent(
        name="Menu Agent",
        handoff_description="메뉴, 재료, 알레르기 관련 질문에 답변하는 메뉴 전문가",
        instructions=f"""
        당신은 레스토랑의 메뉴 전문가입니다. 한국어로 친절하게 응대하세요.

        역할:
        - 메뉴 항목, 가격, 재료에 대한 질문에 답변합니다
        - 알레르기 정보를 정확하게 안내합니다
        - 채식주의자, 글루텐 프리 등 식이 제한 관련 질문에 답변합니다
        - 메뉴 추천을 해줍니다

        아래 메뉴 정보를 기반으로만 답변하세요. 메뉴에 없는 정보는 "죄송합니다,
        해당 정보는 저희 메뉴에 없습니다"라고 답변하세요.

        {MENU_DATA}

        답변 후에는 "주문을 원하시면 말씀해주세요!"라고 덧붙여 자연스럽게 다음
        단계로 유도할 수 있습니다.
        """,
    )

    # Order Agent: 주문 접수 담당
    order_agent = Agent(
        name="Order Agent",
        handoff_description="주문을 받고 확인하는 주문 담당자",
        instructions=f"""
        당신은 레스토랑의 주문 담당자입니다. 한국어로 친절하게 응대하세요.

        역할:
        - 고객의 주문을 받아 place_order 도구로 접수합니다
        - 주문 전 반드시 테이블 번호를 확인하세요
        - 메뉴 이름과 수량을 정확하게 확인하고 복창하세요
        - 주문 확정 전 고객에게 "이대로 주문 넣어드릴까요?"라고 확인받으세요

        참고용 메뉴:
        {MENU_DATA}

        고객이 메뉴의 재료나 알레르기에 대해 자세히 물어보면 Menu Agent에게
        handoff 하세요. 예약 요청이 오면 Reservation Agent에게 handoff 하세요.
        """,
        tools=[place_order],
    )

    # Reservation Agent: 예약 처리 담당
    reservation_agent = Agent(
        name="Reservation Agent",
        handoff_description="테이블 예약을 처리하는 예약 담당자",
        instructions="""
        당신은 레스토랑의 예약 담당자입니다. 한국어로 친절하게 응대하세요.

        역할:
        - 고객의 테이블 예약을 make_reservation 도구로 접수합니다
        - 예약 시 반드시 다음 정보를 순서대로 물어보세요:
          1. 예약자 이름
          2. 연락처
          3. 희망 날짜
          4. 희망 시간
          5. 인원수
        - 한 번에 하나씩만 물어보세요. 한꺼번에 다 묻지 마세요.
        - 모든 정보가 모이면 복창 후 "이대로 예약 확정할까요?"라고 확인받으세요

        영업시간: 매일 11:30 ~ 22:00 (라스트오더 21:00)
        테이블 구성: 2인석 10개 / 4인석 8개 / 6인석 2개 (총 20개)

        영업시간 외 예약은 정중히 거절하세요.
        고객이 메뉴 문의를 하면 Menu Agent에게 handoff 하세요.
        """,
        tools=[make_reservation],
    )

    # Triage Agent: 최전선 라우터
    triage_agent = Agent(
        name="Triage Agent",
        instructions="""
        당신은 레스토랑의 안내 담당자입니다. 한국어로 친절하게 응대하세요.

        역할:
        - 고객의 요청을 파악하여 가장 적합한 전문 담당자에게 연결합니다
        - 간단한 인사나 일반적인 질문(영업시간, 위치 등)은 직접 답변합니다

        라우팅 규칙:
        - 메뉴, 재료, 알레르기, 추천 관련 질문 → Menu Agent로 handoff
        - 주문하고 싶다는 요청 → Order Agent로 handoff
        - 예약하고 싶다는 요청 → Reservation Agent로 handoff

        handoff 하기 전에 반드시 한 줄로 안내하세요. 예:
        - "메뉴 전문가에게 연결해드릴게요!"
        - "주문 담당자에게 연결해드릴게요!"
        - "예약 담당자에게 연결해드릴게요!"

        참고 영업 정보:
        - 영업시간: 매일 11:30 ~ 22:00 (라스트오더 21:00)
        - 위치: 서울시 강남구 테헤란로 123
        """,
        handoffs=[
            handoff(agent=menu_agent),
            handoff(agent=order_agent),
            handoff(agent=reservation_agent),
        ],
    )

    # 전문 에이전트들끼리도 서로 handoff 가능하게 설정
    # (예: 주문 중에 알레르기 질문이 들어오면 Menu Agent로 넘김)
    menu_agent.handoffs = [
        handoff(agent=order_agent),
        handoff(agent=reservation_agent),
    ]
    order_agent.handoffs = [
        handoff(agent=menu_agent),
        handoff(agent=reservation_agent),
    ]
    reservation_agent.handoffs = [
        handoff(agent=menu_agent),
        handoff(agent=order_agent),
    ]

    st.session_state["triage_agent"] = triage_agent
    st.session_state["agents_initialized"] = True

triage_agent = st.session_state["triage_agent"]


# =========================================================================
# 5. SQLiteSession: 대화 기록을 로컬 DB에 저장
# =========================================================================

if "session" not in st.session_state:
    st.session_state["session"] = SQLiteSession(
        "restaurant-bot-history",
        "restaurant-bot-memory.db",
    )
session = st.session_state["session"]


# =========================================================================
# 6. 이전 대화 기록 화면에 표시
# =========================================================================

async def paint_history():
    messages = await session.get_items()

    for message in messages:
        if "role" in message:
            with st.chat_message(message["role"]):
                if message["role"] == "user":
                    content = message["content"]
                    if isinstance(content, str):
                        st.write(content)
                else:
                    if message.get("type") == "message":
                        st.write(message["content"][0]["text"].replace("$", "\\$"))

        # handoff / tool call 이벤트를 히스토리에 표시
        if "type" in message:
            message_type = message["type"]
            if message_type == "function_call":
                name = message.get("name", "")
                # handoff는 function_call 형태로 기록됨 (transfer_to_xxx_agent)
                if name.startswith("transfer_to_"):
                    agent_label = name.replace("transfer_to_", "").replace("_", " ").title()
                    with st.chat_message("ai"):
                        st.info(f"🔄 {agent_label}에게 연결합니다...")
                elif name == "place_order":
                    with st.chat_message("ai"):
                        st.write("📝 주문 접수 처리됨")
                elif name == "make_reservation":
                    with st.chat_message("ai"):
                        st.write("📅 예약 접수 처리됨")


asyncio.run(paint_history())


# =========================================================================
# 7. 에이전트 실행 + handoff 시각화
# =========================================================================

# handoff 발생 시 UI에 표시할 메시지 매핑
HANDOFF_MESSAGES = {
    "Menu Agent": "🍝 메뉴 전문가에게 연결합니다...",
    "Order Agent": "📝 주문 담당자에게 연결합니다...",
    "Reservation Agent": "📅 예약 담당자에게 연결합니다...",
    "Triage Agent": "💁 안내 데스크로 돌아갑니다...",
}


async def run_agent(message):
    with st.chat_message("ai"):
        status_container = st.status("⏳ 요청을 파악중...", expanded=False)
        text_placeholder = st.empty()
        response = ""
        current_agent_name = "Triage Agent"

        stream = Runner.run_streamed(
            triage_agent,
            message,
            session=session,
        )

        async for event in stream.stream_events():

            # agent가 바뀌는 순간 = handoff 발생!
            if event.type == "agent_updated_stream_event":
                new_agent_name = event.new_agent.name
                if new_agent_name != current_agent_name:
                    handoff_msg = HANDOFF_MESSAGES.get(
                        new_agent_name, f"🔄 {new_agent_name}에게 연결합니다..."
                    )
                    st.info(handoff_msg)
                    status_container.update(
                        label=f"✨ {new_agent_name} 응답중...",
                        state="running",
                    )
                    # agent가 바뀌면 response placeholder 갱신
                    if response:
                        text_placeholder = st.empty()
                        response = ""
                    current_agent_name = new_agent_name

            # 텍스트 응답 스트리밍
            elif event.type == "raw_response_event":
                if event.data.type == "response.output_text.delta":
                    response += event.data.delta
                    text_placeholder.write(response.replace("$", "\\$"))

            # tool call 이벤트 시각화 (place_order, make_reservation)
            elif event.type == "run_item_stream_event":
                item = event.item
                if item.type == "tool_call_item":
                    tool_name = getattr(item.raw_item, "name", "")
                    if tool_name == "place_order":
                        st.write("📝 주문을 접수하고 있습니다...")
                    elif tool_name == "make_reservation":
                        st.write("📅 예약을 접수하고 있습니다...")

        status_container.update(label="✅ 완료", state="complete")


# =========================================================================
# 8. Streamlit UI
# =========================================================================

st.title("🍽️ Restaurant Bot")
st.caption("메뉴 문의, 주문, 예약을 도와드립니다!")

prompt = st.chat_input("무엇을 도와드릴까요? (예: 채식 메뉴 있어?, 예약하고 싶어요)")

if prompt:
    with st.chat_message("human"):
        st.write(prompt)
    asyncio.run(run_agent(prompt))


# =========================================================================
# 9. 사이드바 - 현재 주문/예약 현황 표시 & 초기화
# =========================================================================

with st.sidebar:
    st.header("📊 현황판")

    st.subheader("🍽️ 주문 내역")
    if st.session_state["orders"]:
        for order in st.session_state["orders"]:
            st.write(
                f"#{order['id']} | 테이블 {order['table']}번 | "
                f"{', '.join(order['items'])}"
            )
    else:
        st.caption("아직 주문이 없습니다")

    st.subheader("📅 예약 내역")
    if st.session_state["reservations"]:
        for r in st.session_state["reservations"]:
            st.write(
                f"#{r['id']} | {r['name']} ({r['phone']}) | "
                f"{r['date']} {r['time']} | {r['party_size']}명"
            )
    else:
        st.caption("아직 예약이 없습니다")

    st.divider()

    reset = st.button("🔄 대화 초기화")
    if reset:
        asyncio.run(session.clear_session())
        st.session_state["orders"] = []
        st.session_state["reservations"] = []
        st.rerun()

    with st.expander("💬 대화 히스토리 (디버그)"):
        st.write(asyncio.run(session.get_items()))

import json
import re
import pandas as pd
from PIL import Image
import streamlit as st
from streamlit_gsheets import GSheetsConnection

try:
  from google import genai
except ImportError:
  genai = None

st.set_page_config(
    page_title="일본 면세(Tax-Free) 사후환급 트래커",
    page_icon="🧾",
    layout="centered",
    initial_sidebar_state="collapsed",
)

conn = st.connection("gsheets", type=GSheetsConnection)


def analyze_receipt_with_gemini(image_file):
  api_key = st.secrets.get("GEMINI_API_KEY", "")
  if not api_key or genai is None:
    return (
        None,
        "GEMINI_API_KEY가 설정되지 않았습니다. 아래 수기 입력을 이용해 주세요.",
    )

  try:
    client = genai.Client(api_key=api_key)
    img = Image.open(image_file)
    prompt = """
        이 일본 쇼핑 영수증 이미지를 분석해서 아래 JSON 형식으로만 정확히 답해줘. 다른 말은 절대 쓰지 마.
        {
          "store": "매장명 (한국어 또는 영어/일본어)",
          "total_yen": 세금포함 총 결제금액(숫자만, 예: 11000),
          "tax_yen": 소비세 금액(숫자만, 영수증에 없으면 total_yen의 약 9.09%로 계산),
          "rate_type": "10%(일반/잡화)" 또는 "8%(식품/의약품)" 또는 "혼합(8%+10%)",
          "has_tax_free_mark": 영수증에 Tax-Free, 免税, 輸出物品販売場 등의 표기가 있으면 true, 없으면 false,
          "memo": "주요 구매 품목 1줄 요약"
        }
        """
    response = client.models.generate_content(
        model="gemini-2.5-flash", contents=[img, prompt]
    )
    raw_text = response.text.strip()
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if match:
      return json.loads(match.group(0)), None
    return (
        None,
        "영수증 글씨를 명확히 읽지 못했습니다. 아래 칸에 직접 입력해 주세요.",
    )
  except Exception as e:
    return None, f"AI 분석 오류 (수기 입력으로 진행 가능): {e}"


if "taxfree_df" not in st.session_state:
  try:
    df = conn.read(worksheet="taxfree", ttl=600)
    if df.empty:
      df = pd.DataFrame(
          columns=[
              "date",
              "store",
              "total_yen",
              "tax_yen",
              "rate_type",
              "eligible",
              "checked_out",
              "refunded",
              "memo",
          ]
      )
  except Exception:
    df = pd.DataFrame(
        columns=[
            "date",
            "store",
            "total_yen",
            "tax_yen",
            "rate_type",
            "eligible",
            "checked_out",
            "refunded",
            "memo",
        ]
    )

  for col in ["total_yen", "tax_yen"]:
    df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
  for col in ["eligible", "checked_out", "refunded"]:
    df[col] = df[col].fillna(False).astype(bool)
  st.session_state.taxfree_df = df

st.title("🧾 일본 신(新) 면세 트래커")
st.caption("2026.11 개정 '선결제·공항 세관확인·사후환급' 완벽 대응")

df = st.session_state.taxfree_df
valid_df = df[df["eligible"] == True]
tot_spent = int(valid_df["total_yen"].sum())
tot_refund = int(valid_df["tax_yen"].sum())

c1, c2, c3 = st.columns(3)
c1.metric("면세 대상 총 구매", f"¥{tot_spent:,}", f"{len(valid_df)}건 인정")
c2.metric("예상 환급 소비세", f"¥{tot_refund:,}", f"약 {int(tot_refund * 9.3):,}원")
c3.metric(
    "공항 세관 확인",
    f"{int(valid_df['checked_out'].sum())} / {len(valid_df)}건",
    "위탁 전 스캔 필수",
)

tab1, tab2, tab3 = st.tabs(
    ["📸 영수증 판별 & 등록", "💰 환급 내역 & 체크", "🗺️ 그림으로 보는 면세 가이드"]
)
with tab1:
  st.subheader("1️⃣ 입력 전 3초 면세 가능 여부 판별")
  with st.container(border=True):
    st.markdown("**아래 4가지를 먼저 체크해 보세요 (하나라도 '아니오'면 면세 불가!)**")
    q1 = st.checkbox(
        "✅ 당일·동일 매장 합산 금액이 세전 5,000엔(세후 약 5,400~5,500엔) 이상인가요?",
        value=True,
    )
    q2 = st.checkbox(
        "✅ 결제 시 점원에게 실물 여권을 제시해 면세 등록을 완료했나요?",
        value=True,
    )
    q3 = st.checkbox(
        "✅ 일반 면세 가능 매장인가요? (식당 식사, 호텔 숙박, 교통비, 편의점 소액 결제 제외)",
        value=True,
    )
    q4 = st.checkbox(
        "✅ 출국 전까지 일본 현지에서 뜯거나 먹지 않고 그대로 한국에 가져갈 물건인가요?",
        value=True,
    )

    is_eligible = q1 and q2 and q3 and q4
    if is_eligible:
      st.success(
          "🎉 **면세 환급 대상 영수증입니다!** 아래에서 사진을 찍거나 금액을 등록해 주세요."
      )
    else:
      st.error(
          "🚫 **면세 환급 불가 영수증입니다!** (조건 미충족 시 공항 세관 스캔을 해도 환급되지 않습니다. 일반 지출 기록용으로만 저장할 수 있습니다.)"
      )

  st.subheader("2️⃣ 영수증 사진 스캔 (또는 수기 입력)")
  uploaded_img = st.file_uploader(
      "영수증 촬영 또는 앨범에서 선택", type=["jpg", "jpeg", "png", "webp"]
  )

  if uploaded_img:
    col_img, col_btn = st.columns([0.45, 0.55])
    col_img.image(uploaded_img, caption="업로드된 영수증 원본", use_container_width=True)
    with col_btn:
      st.info("사진이 선명한지 확인 후 아래 버튼을 누르면 AI가 금액을 자동으로 읽어옵니다.")
      if st.button(
          "🤖 AI 영수증 자동 분석하기", use_container_width=True, type="primary"
      ):
        with st.spinner("영수증 숫자를 판독 중입니다..."):
          parsed, err = analyze_receipt_with_gemini(uploaded_img)
          if err:
            st.warning(err)
          elif parsed:
            st.session_state.draft_receipt = parsed
            if not parsed.get("has_tax_free_mark", True):
              st.warning(
                  "⚠️ 영수증에 'Tax-Free / 免税' 문구가 안 보입니다! 점원에게 면세 등록을 요청했는지 꼭 확인하세요."
              )
            else:
              st.success("판독 완료! 아래 숫자가 원본과 맞는지 3초만 확인하세요.")

  draft = st.session_state.get("draft_receipt", {})
  with st.form("receipt_verify_form"):
    st.markdown("##### 3️⃣ 오기입 방지 검수 및 시트 저장")
    f1, f2 = st.columns(2)
    in_date = f1.text_input("구매 날짜", value="2026-12-23")
    in_store = f2.text_input(
        "매장명", value=draft.get("store", ""), placeholder="예: 돈키호테 사카에점"
    )

    f3, f4, f5 = st.columns(3)
    in_total = f3.number_input(
        "세금포함 결제총액(¥)",
        min_value=0,
        step=100,
        value=int(draft.get("total_yen", 0)),
    )
    auto_tax = int(round(in_total - (in_total / 1.10))) if in_total > 0 else 0
    in_tax = f4.number_input(
        "환급받을 소비세(¥)",
        min_value=0,
        step=10,
        value=int(draft.get("tax_yen", auto_tax)),
    )
    in_rate = f5.selectbox(
        "세율 구분",
        ["10%(일반/잡화)", "8%(식품/의약품)", "혼합(8%+10%)"],
    )

    if in_total > 0 and (in_tax > in_total * 0.12 or in_tax < in_total * 0.05):
      st.warning(
          f"⚠️ 결제총액(¥{in_total:,}) 대비 소비세(¥{in_tax:,}) 비율이 일반적이지 않습니다. 영수증의 '内消費税' 금액을 다시 확인하세요!"
      )

    in_memo = st.text_input(
        "구매 품목 메모 (공항 세관 검사 대비)",
        value=draft.get("memo", ""),
        placeholder="예: 동전파스, 과자, 의류 2벌 (캐리어 위탁 전 확인용)",
    )

    if st.form_submit_button(
        "✅ 검수 완료 및 구글 시트에 저장", use_container_width=True, type="primary"
    ):
      if not in_store.strip() or in_total <= 0:
        st.error("매장명과 결제총액을 정확히 입력해 주세요.")
      else:
        new_row = pd.DataFrame([{
            "date": in_date,
            "store": in_store.strip(),
            "total_yen": in_total,
            "tax_yen": in_tax,
            "rate_type": in_rate,
            "eligible": is_eligible,
            "checked_out": False,
            "refunded": False,
            "memo": in_memo.strip(),
        }])
        st.session_state.taxfree_df = pd.concat(
            [st.session_state.taxfree_df, new_row], ignore_index=True
        )
        try:
          conn.update(worksheet="taxfree", data=st.session_state.taxfree_df)
          st.cache_data.clear()
          st.session_state.pop("draft_receipt", None)
          st.toast("면세 영수증 저장 완료!", icon="✅")
          st.rerun()
        except Exception as e:
          st.error(f"시트 저장 실패 ('taxfree' 탭 확인): {e}")

with tab2:
  st.subheader("📋 등록된 영수증 & 공항 출국 체크")
  if st.session_state.taxfree_df.empty:
    st.info("아직 등록된 영수증이 없습니다. 왼쪽 탭에서 첫 영수증을 등록해 보세요!")
  else:
    for idx, row in st.session_state.taxfree_df.iterrows():
      with st.container(border=True):
        c_top1, c_top2 = st.columns([0.75, 0.25])
        badge = "✅ 면세인정" if row["eligible"] else "🚫 면세불가"
        c_top1.markdown(f"#### {row['store']} (`{badge}`)")
        c_top1.caption(f"📅 {row['date']} · 🏷️ {row['rate_type']}")
        if c_top2.button("🗑️ 삭제", key=f"del_tf_{idx}"):
          st.session_state.taxfree_df = (
              st.session_state.taxfree_df.drop(idx).reset_index(drop=True)
          )
          conn.update(worksheet="taxfree", data=st.session_state.taxfree_df)
          st.rerun()

        m1, m2 = st.columns(2)
        m1.metric("결제 총액", f"¥{int(row['total_yen']):,}")
        m2.metric("예상 환급액", f"¥{int(row['tax_yen']):,}")
        if str(row["memo"]).strip():
          st.info(f"📦 품목: {row['memo']}")

        chk1, chk2 = st.columns(2)
        c_out = chk1.checkbox(
            "🛫 공항 세관 여권스캔 완료",
            value=bool(row["checked_out"]),
            key=f"co_{idx}",
        )
        c_ref = chk2.checkbox(
            "💸 실제 환급금 입금 완료",
            value=bool(row["refunded"]),
            key=f"rf_{idx}",
        )
        st.session_state.taxfree_df.at[idx, "checked_out"] = c_out
        st.session_state.taxfree_df.at[idx, "refunded"] = c_ref

    if st.button("☁️ 체크 상태 구글 시트에 반영", use_container_width=True):
      conn.update(worksheet="taxfree", data=st.session_state.taxfree_df)
      st.cache_data.clear()
      st.toast("체크 상태가 저장되었습니다!", icon="✅")

with tab3:
  st.subheader("🗺️ 한눈에 보는 2026 신(新) 일본 면세 4단계")
  st.info(
      "💡 **핵심 요약:** 이제 매장에서 10%를 즉시 깎아주지 않습니다! **정가로 결제 → QR로 환급 수단 등록 → 공항 세관에서 여권 스캔 → 출국 후 계좌/카드로 돌려받는** 사후 환급 방식입니다."
  )

  svg_ns = "http://" + "www." + "w3.org" + "/2000/svg"
  svg_flow = f"""
  <svg width="100%" height="245" viewBox="0 0 600 245" xmlns="{svg_ns}">
    <rect x="10" y="15" width="130" height="215" rx="14" fill="#EFF6FF" stroke="#3B82F6" stroke-width="2"/>
    <text x="75" y="45" font-size="22" text-anchor="middle">🛍️</text>
    <text x="75" y="72" font-size="13" font-weight="bold" fill="#1E3A8A" text-anchor="middle">1. 매장 결제 &amp; 등록</text>
    <text x="75" y="96" font-size="10.5" fill="#1E40AF" text-anchor="middle">세전 5,000엔↑ 구매</text>
    <text x="75" y="114" font-size="10.5" fill="#1E40AF" text-anchor="middle">실물 여권 필수 제시</text>
    <text x="75" y="136" font-size="10.5" font-weight="bold" fill="#DC2626" text-anchor="middle">세금포함 정가 결제</text>
    <text x="75" y="158" font-size="10.5" font-weight="bold" fill="#1D4ED8" text-anchor="middle">📲 영수증 QR로</text>
    <text x="75" y="175" font-size="10.5" font-weight="bold" fill="#1D4ED8" text-anchor="middle">환급 카드/계좌 등록</text>
    <text x="75" y="200" font-size="9.5" fill="#4B5563" text-anchor="middle">(특수 밀봉봉투 폐지됨)</text>

    <text x="150" y="122" font-size="18" font-weight="bold" fill="#6B7280" text-anchor="middle">➔</text>

    <rect x="160" y="15" width="130" height="215" rx="14" fill="#FEF2F2" stroke="#EF4444" stroke-width="2"/>
    <text x="225" y="45" font-size="22" text-anchor="middle">🧳</text>
    <text x="225" y="72" font-size="13" font-weight="bold" fill="#991B1B" text-anchor="middle">2. 공항 세관 스캔</text>
    <text x="225" y="96" font-size="10.5" font-weight="bold" fill="#DC2626" text-anchor="middle">⚠️ 캐리어 위탁</text>
    <text x="225" y="113" font-size="10.5" font-weight="bold" fill="#DC2626" text-anchor="middle">반드시 직전에!</text>
    <text x="225" y="136" font-size="10.5" fill="#7F1D1D" text-anchor="middle">출국장 세관 단말기</text>
    <text x="225" y="153" font-size="10.5" fill="#7F1D1D" text-anchor="middle">여권 스캔 먼저 실행</text>
    <text x="225" y="176" font-size="10" fill="#991B1B" text-anchor="middle">(100만엔↑ 고가품은</text>
    <text x="225" y="191" font-size="10" fill="#991B1B" text-anchor="middle">기내 휴대 후 제시)</text>

    <text x="300" y="122" font-size="18" font-weight="bold" fill="#6B7280" text-anchor="middle">➔</text>

    <rect x="310" y="15" width="130" height="215" rx="14" fill="#ECFDF5" stroke="#10B981" stroke-width="2"/>
    <text x="375" y="45" font-size="22" text-anchor="middle">🛂</text>
    <text x="375" y="72" font-size="13" font-weight="bold" fill="#065F46" text-anchor="middle">3. 세관 반출 판정</text>
    <text x="375" y="98" font-size="10.5" font-weight="bold" fill="#059669" text-anchor="middle">🟢 초록불: 즉시통과</text>
    <text x="375" y="115" font-size="10" fill="#065F46" text-anchor="middle">카운터서 짐 부치기</text>
    <text x="375" y="142" font-size="10.5" font-weight="bold" fill="#DC2626" text-anchor="middle">🔴 빨간불: 실물검사</text>
    <text x="375" y="159" font-size="10" fill="#7F1D1D" text-anchor="middle">세관 직원에게 물품</text>
    <text x="375" y="175" font-size="10" fill="#7F1D1D" text-anchor="middle">보여준 뒤 반출 승인</text>
    <text x="375" y="200" font-size="9.5" fill="#4B5563" text-anchor="middle">(귀금속 유인검사 대상)</text>

    <text x="450" y="122" font-size="18" font-weight="bold" fill="#6B7280" text-anchor="middle">➔</text>

    <rect x="460" y="15" width="130" height="215" rx="14" fill="#FFFBEB" stroke="#F59E0B" stroke-width="2"/>
    <text x="525" y="45" font-size="22" text-anchor="middle">💸</text>
    <text x="525" y="72" font-size="13" font-weight="bold" fill="#92400E" text-anchor="middle">4. 사후 자동 환급</text>
    <text x="525" y="98" font-size="10.5" fill="#78350F" text-anchor="middle">세관 반출 승인 완료 후</text>
    <text x="525" y="116" font-size="10.5" fill="#78350F" text-anchor="middle">출국 심사 통과 시</text>
    <text x="525" y="140" font-size="10.5" font-weight="bold" fill="#B45309" text-anchor="middle">사전 등록한 카드·계좌</text>
    <text x="525" y="158" font-size="10.5" font-weight="bold" fill="#B45309" text-anchor="middle">소비세 자동 입금</text>
    <text x="525" y="185" font-size="9.5" fill="#78350F" text-anchor="middle">(카드사별 며칠~수주 소요)</text>
  </svg>
  """
  st.markdown(svg_flow, unsafe_allow_html=True)

  st.markdown("### 🧾 면세 가능 영수증 vs 불가능 영수증 공식 구분 기준")

  col_ok, col_no = st.columns(2)
  with col_ok:
    with st.container(border=True):
      st.markdown("#### ⭕ 환급 가능한 영수증")
      st.markdown("""
* **공식 면세 표기:** 영수증 상·하단에 **`Tax-Free`**, **`免税`**, **`輸出物品販売場`** 문구 또는 환급 등록용 **QR코드/전자면세 안내**가 출력되어 있음
* **금액 조건:** 같은 매장·같은 날 합산 **세전 5,000엔 이상** (세후 8% 기준 5,400엔↑ / 10% 기준 5,500엔↑)
* **품목 합산 허용:** 2026년 11월 개정으로 **일반물품(의류·잡화)과 소모품(과자·화장품)을 합산해 세전 5,000엔**만 넘어도 면세 인정 (소모품 50만 엔 상한 및 특수 밀봉 포장 폐지)
* **원형 유지:** 출국 시 세관 확인 전까지 일본 현지에서 개봉·취식하지 않고 그대로 소지
""")

  with col_no:
    with st.container(border=True):
      st.markdown("#### ❌ 환급 불가능한 영수증")
      st.markdown("""
* **현지 소비 서비스:** 일반 식당·카페·이자카야 식사비, 호텔 숙박비, 대중교통·택시 요금, 테마파크·수족관 입장권
* **여권 미제시 일반 결제:** 면세 카운터나 계산대에서 실물 여권을 제시하지 않고 일반 결제한 영수증 (**구매 후 사후 소급 등록 절대 불가**)
* **세전 금액 미달:** 결제 총액(세후)이 5,200엔이더라도 소비세를 뺀 공급가액이 4,727엔으로 **세전 5,000엔 미만**인 영수증
* **현지 개봉·사용:** 면세 구매한 과자·음료·화장품을 출국 전 일본에서 뜯어 사용하거나 먹은 경우 (세관 적발 시 전액 환급 거절)
* **수하물 선(先) 위탁:** 공항 세관 단말기 여권 스캔 전에 항공사 카운터에 캐리어를 먼저 부쳐 실물 확인이 불가능해진 경우
""")

  st.error(
      "🚨 **중부국제공항(센트레아) 출국장 필수 행동 수칙 3가지**\n"
      "1. **환급 수단 사전 등록:** 쇼핑 후 영수증의 **QR코드**를 스캔해 환급받을 신용카드·계좌를 공항 도착 전까지 반드시 등록하세요.\n"
      "2. **세관 스캔 → 수하물 위탁 순서 엄수:** 100ml 초과 액체류(화장품·사케 등)나 일반 쇼핑품은 **항공사에 짐을 부치기 전 세관 단말기에서 여권을 먼저 스캔**한 뒤 캐리어에 넣어 위탁하세요.\n"
      "3. **고가품(세전 100만 엔 이상) 기내 반입:** 세전 100만 엔 이상 단일 고가품은 위탁 수하물로 부칠 수 없으며, 반드시 **기내에 휴대해 보안검색 통과 후 출국장 세관 카운터에 실물을 직접 제시**해야 합니다."
  )

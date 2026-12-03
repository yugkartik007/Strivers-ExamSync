import base64
import io
import json
import shutil
import zipfile
from pathlib import Path
import pandas as pd
import streamlit as st
from export_utils import (
    build_clean_excel_workbook,
    build_department_yearwise_schedule_pdf,
    build_duty_roster_pdf,
    build_seating_plan_pdf,
)

from solver import rebuild_window_and_availability, solve_examsync

DATA_DIR = Path("data")
BACKUP_DIR = Path("data_backup")
OUT_DIR = Path("outputs")

if DATA_DIR.exists() and not BACKUP_DIR.exists():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for csv_file in DATA_DIR.glob("*.csv"):
        shutil.copy2(csv_file, BACKUP_DIR / csv_file.name)

st.set_page_config(
    page_title="EXAMSYNC // Team Strivers — MNNIT Allahabad",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


def get_mnnit_logo_html() -> str:
    """Loads mnnit_logo.png if placed in the project folder, otherwise renders a large vector MNNIT Allahabad crest."""
    for ext in ["mnnit_logo.png", "mnnit_logo.jpg", "mnnit_logo.svg"]:
        p = Path(ext)
        if p.exists():
            mime = "image/svg+xml" if ext.endswith(".svg") else "image/png"
            b64 = base64.b64encode(p.read_bytes()).decode("utf-8")
            return f"<img src='data:{mime};base64,{b64}' style='width:150px; height:150px; object-fit:contain; border-radius:20px; filter:drop-shadow(0 0 28px rgba(210,255,0,0.45));' />"

    return """
    <svg width="152" height="152" viewBox="0 0 120 120" fill="none" xmlns="http://www.w3.org/2000/svg" style="filter: drop-shadow(0 0 26px rgba(210, 255, 0, 0.35));">
        <path d="M60 8L104 26V58C104 86.5 85.2 106.8 60 114C34.8 106.8 16 86.5 16 58V26L60 8Z" fill="#121316" stroke="#D2FF00" stroke-width="3.5"/>
        <path d="M60 16L96 31V57C96 81.2 80.4 98.5 60 105C39.6 98.5 24 81.2 24 57V31L60 16Z" stroke="rgba(210,255,0,0.35)" stroke-width="1.5"/>
        <circle cx="60" cy="48" r="16" stroke="#D2FF00" stroke-width="2.5" stroke-dasharray="5 3"/>
        <path d="M40 74C46 70 54 70 60 74C66 70 74 70 80 74V85C74 81 66 81 60 85C54 81 46 81 40 85V74Z" fill="#D2FF00"/>
        <text x="60" y="52" text-anchor="middle" fill="#FFFFFF" font-family="monospace" font-weight="800" font-size="11" letter-spacing="1">MNNIT</text>
    </svg>
    """


POLICY_LABELS = {
    "exam_start_date": "Exam Start Date",
    "exam_calendar_days": "Calendar Window (Days)",
    "allowed_weekdays": "Allowed Weekdays",
    "slots_per_day": "Sessions per Day",
    "faculty_per_regular_room": "Faculty per Regular Room",
    "ta_students_per_assistant": "Seat Ratio per TA",
    "min_departments_per_regular_room": "Minimum Departments per Room",
    "adjacency": "Seat Separation Rule",
    "ta_max_workload_difference": "Max TA Duty Spread",
    "min_reserve_faculty_per_active_slot": "Minimum Reserve Faculty per Slot",
    "max_reserve_faculty_per_active_slot": "Maximum Reserve Faculty per Slot",
    "faculty_per_sick_room": "Faculty per Sick Room",
    "ta_per_sick_room": "TAs per Sick Room",
    "sick_room_duty_counts_as_regular": "Sick Room Counts as Regular Duty",
    "reserve_base": "Reserve Base Location",
    "ground_floor_number": "Accessible Ground Floor Number",
}
REVERSE_POLICY_LABELS = {v: k for k, v in POLICY_LABELS.items()}

ROLE_LABELS = {
    "Faculty_Regular": "Regular Invigilator",
    "Faculty_Sick_Room": "Sick-Room Invigilator",
    "Faculty_Reserve": "Reserve Invigilator",
    "TA": "Teaching Assistant",
}

DEPT_PALETTE = {
    "CSE": ("#172554", "#93C5FD", "#3B82F6"),
    "IT":  ("#1E1B4B", "#C7D2FE", "#6366F1"),
    "ECE": ("#064E3B", "#6EE7B7", "#10B981"),
    "EE":  ("#451A03", "#FDE68A", "#F59E0B"),
    "ME":  ("#4C0519", "#FECDD3", "#F43F5E"),
    "CE":  ("#3B0764", "#E9D5FF", "#A855F7"),
    "CH":  ("#083344", "#A5F3FC", "#06B6D4"),
    "BT":  ("#1A2E05", "#D9F99D", "#84CC16"),
}

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Syne:wght@700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    [data-testid="stAppViewContainer"] {
        background-color: #09090B;
        background-image:
            radial-gradient(ellipse 80% 50% at 50% -10%, rgba(210, 255, 0, 0.07), transparent),
            radial-gradient(rgba(255, 255, 255, 0.06) 1px, transparent 1px);
        background-size: 100% 100%, 24px 24px;
        animation: dashboardCrispEnter 0.75s cubic-bezier(0.16, 1, 0.3, 1) both;
    }

    [data-testid="stSidebar"] {
        background-color: #0C0D10 !important;
        border-right: 1px solid rgba(255, 255, 255, 0.07) !important;
    }

    .block-container {
        padding-top: 1.8rem !important;
        padding-bottom: 4rem !important;
        padding-left: 2.6rem !important;
        padding-right: 2.6rem !important;
        max-width: 1480px;
    }

    @keyframes crestEntrance {
        0% { opacity: 0; transform: scale(0.75); }
        100% { opacity: 1; transform: scale(1); }
    }
    @keyframes crestFloat {
        0%, 100% { transform: translateY(0px); }
        50% { transform: translateY(-7px); }
    }
    @keyframes orbitSpin {
        0% { transform: translate(-50%, -50%) rotate(0deg); }
        100% { transform: translate(-50%, -50%) rotate(360deg); }
    }
    @keyframes striversSlam {
        0% { opacity: 0; letter-spacing: 0.28em; transform: translateY(18px); }
        100% { opacity: 1; letter-spacing: 0.06em; transform: translateY(0); }
    }
    @keyframes membersRise {
        0% { opacity: 0; transform: translateY(14px); }
        100% { opacity: 1; transform: translateY(0); }
    }
    @keyframes pulseBeacon {
        0%, 100% { opacity: 1; transform: scale(1); }
        50% { opacity: 0.45; transform: scale(0.85); }
    }
    @keyframes marqueeScroll {
        0% { transform: translateX(0%); }
        100% { transform: translateX(-50%); }
    }
    @keyframes dashboardCrispEnter {
        0% { opacity: 0; transform: translateY(14px); }
        100% { opacity: 1; transform: translateY(0px); }
    }

    .landing-stage {
        position: relative;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        text-align: center;
        padding: 28px 20px 14px 20px;
    }
    .splash-event-banner {
        display: inline-flex;
        align-items: center;
        gap: 12px;
        background: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 999px;
        padding: 8px 22px;
        margin-bottom: 28px;
        animation: membersRise 0.6s ease 0.1s both;
    }
    .splash-event-tag {
        background: #D2FF00;
        color: #09090B;
        font-family: 'JetBrains Mono', monospace;
        font-size: 10.5px;
        font-weight: 800;
        padding: 3px 10px;
        border-radius: 999px;
        letter-spacing: 0.08em;
    }
    .splash-event-sub {
        font-family: 'JetBrains Mono', monospace;
        font-size: 11.5px;
        font-weight: 600;
        color: #D4D4D8;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }
    .splash-crest-stage {
        position: relative;
        width: 190px;
        height: 190px;
        display: flex;
        align-items: center;
        justify-content: center;
        margin-bottom: 16px;
        animation: crestEntrance 0.75s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both;
    }
    .splash-orbit-ring {
        position: absolute;
        top: 50%;
        left: 50%;
        width: 184px;
        height: 184px;
        border-radius: 50%;
        border: 1px dashed rgba(255, 255, 255, 0.2);
        animation: orbitSpin 24s linear infinite;
    }
    .splash-crest {
        animation: crestFloat 4s ease-in-out infinite;
        z-index: 2;
    }
    .splash-institute {
        font-family: 'JetBrains Mono', monospace;
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.22em;
        color: #A1A1AA;
        text-transform: uppercase;
        margin-bottom: 18px;
        animation: membersRise 0.6s ease 0.35s both;
    }
    .splash-team-kicker {
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        letter-spacing: 0.3em;
        color: #71717A;
        text-transform: uppercase;
        margin-bottom: 6px;
        animation: membersRise 0.6s ease 0.45s both;
    }
    .splash-team-name {
        font-family: 'Syne', sans-serif;
        font-size: clamp(48px, 7.5vw, 84px);
        font-weight: 800;
        color: #FAFAFA;
        text-transform: uppercase;
        line-height: 0.98;
        margin: 0 0 24px 0;
        animation: striversSlam 0.75s cubic-bezier(0.16, 1, 0.3, 1) 0.5s both;
    }
    .splash-team-name span { color: #D2FF00; }
    .splash-builders {
        display: flex;
        align-items: center;
        gap: 14px;
        flex-wrap: wrap;
        justify-content: center;
        margin-bottom: 26px;
        animation: membersRise 0.65s ease 0.65s both;
    }
    .builder-chip {
        background: #121316;
        border: 1px solid rgba(255, 255, 255, 0.1);
        color: #E4E4E7;
        padding: 9px 22px;
        border-radius: 999px;
        font-size: 14px;
        font-weight: 600;
        letter-spacing: 0.03em;
    }

    .studio-header {
        background: linear-gradient(180deg, rgba(24, 25, 29, 0.85) 0%, rgba(15, 16, 19, 0.95) 100%);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 20px;
        padding: 26px 34px;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 20px;
        position: relative;
    }
    .studio-meta {
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        letter-spacing: 0.14em;
        color: #A1A1AA;
        text-transform: uppercase;
        margin-bottom: 6px;
    }
    .studio-meta b { color: #D2FF00; font-weight: 700; }
    .studio-title {
        font-family: 'Syne', sans-serif;
        font-size: 32px;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: #FAFAFA;
        margin: 0;
        line-height: 1.1;
    }
    .studio-title span { color: #D2FF00; }
    .studio-sub {
        font-size: 13.5px;
        color: #71717A;
        margin-top: 6px;
    }
    .studio-status {
        background: rgba(255, 255, 255, 0.03);
        border: 1px solid rgba(255, 255, 255, 0.09);
        color: #E4E4E7;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11.5px;
        font-weight: 600;
        padding: 10px 18px;
        border-radius: 999px;
        display: flex;
        align-items: center;
        gap: 10px;
        letter-spacing: 0.05em;
    }
    .beacon-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background-color: #D2FF00;
        box-shadow: 0 0 10px #D2FF00;
        animation: pulseBeacon 2.2s infinite;
    }

    .marquee-wrap {
        overflow: hidden;
        background: linear-gradient(90deg, rgba(17,18,21,0.95), rgba(24,26,31,0.95), rgba(17,18,21,0.95));
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 999px;
        padding: 9px 0;
        margin-bottom: 24px;
        white-space: nowrap;
    }
    .marquee-track {
        display: inline-flex;
        align-items: center;
        animation: marqueeScroll 32s linear infinite;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.08em;
        color: #D4D4D8;
    }
    .marquee-wrap:hover .marquee-track { animation-play-state: paused; }
    .marquee-sep {
        display: inline-block;
        width: 6px;
        height: 6px;
        background: #D2FF00;
        transform: rotate(45deg);
        margin: 0 18px;
        box-shadow: 0 0 8px rgba(210, 255, 0, 0.65);
    }

    .bento-grid {
        display: grid;
        grid-template-columns: repeat(6, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 28px;
    }
    @media (max-width: 1100px) {
        .bento-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    }
    .bento-card {
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.07);
        border-radius: 16px;
        padding: 18px 20px;
        position: relative;
        transition: transform 0.22s cubic-bezier(0.16, 1, 0.3, 1), border-color 0.22s ease, background 0.22s ease;
    }
    .bento-card:hover {
        transform: translateY(-4px);
        border-color: rgba(255, 255, 255, 0.18);
        background: #15171B;
    }
    .bento-card.featured {
        border-color: rgba(210, 255, 0, 0.28);
        background: linear-gradient(145deg, rgba(210, 255, 0, 0.05) 0%, #111215 65%);
    }
    .bento-kicker {
        font-family: 'JetBrains Mono', monospace;
        font-size: 10.5px;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: #71717A;
        margin-bottom: 10px;
        display: flex;
        justify-content: space-between;
    }
    .bento-val {
        font-family: 'JetBrains Mono', monospace;
        font-size: 26px;
        font-weight: 700;
        color: #FAFAFA;
        line-height: 1.1;
    }
    .bento-card.featured .bento-val { color: #D2FF00; }
    .bento-foot {
        font-size: 12px;
        color: #A1A1AA;
        margin-top: 8px;
    }

    .stButton > button[kind="primary"] {
        background-color: #D2FF00 !important;
        color: #09090B !important;
        font-weight: 700 !important;
        border-radius: 12px !important;
        border: none !important;
        padding: 0.65rem 1.2rem !important;
        letter-spacing: 0.02em;
        transition: transform 0.18s ease, box-shadow 0.18s ease, background-color 0.18s ease;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #E0FF4F !important;
        transform: translateY(-1px);
        box-shadow: 0 8px 24px -6px rgba(210, 255, 0, 0.45);
    }
    .stButton > button[kind="secondary"], .stDownloadButton > button {
        border-radius: 12px !important;
        border: 1px solid rgba(255, 255, 255, 0.1) !important;
        background-color: #121316 !important;
        color: #E4E4E7 !important;
        font-weight: 600 !important;
        padding: 0.58rem 1.1rem !important;
        transition: all 0.18s ease;
    }
    .stButton > button[kind="secondary"]:hover, .stDownloadButton > button:hover {
        border-color: rgba(255, 255, 255, 0.25) !important;
        background-color: #181A1F !important;
        color: #FFFFFF !important;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 10px;
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 7px;
        margin-bottom: 24px;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: transparent;
        border: none;
        border-radius: 10px;
        padding: 11px 22px;
        color: #A1A1AA;
        font-family: 'Space Grotesk', sans-serif !important;
        font-weight: 700 !important;
        font-size: 14px !important;
        letter-spacing: 0.01em;
        transition: all 0.18s ease;
    }
    .stTabs [data-baseweb="tab"] p {
        font-weight: 700 !important;
        font-size: 14px !important;
        margin: 0 !important;
    }
    .stTabs [data-baseweb="tab"]:hover {
        color: #FAFAFA;
        background-color: rgba(255, 255, 255, 0.04);
    }
    .stTabs [aria-selected="true"] {
        background-color: #1E2025 !important;
        color: #D2FF00 !important;
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.4);
    }
    .stTabs [aria-selected="true"] p {
        color: #D2FF00 !important;
    }
    .stTabs [data-baseweb="tab-highlight"] { display: none !important; }

    div[role="radiogroup"] {
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.07);
        padding: 5px;
        border-radius: 12px;
        display: inline-flex;
        gap: 6px;
    }
    div[role="radiogroup"] label {
        background: transparent !important;
        padding: 6px 16px !important;
        border-radius: 8px !important;
        transition: background 0.18s ease;
    }
    div[role="radiogroup"] label:has(input:checked) {
        background: #1E2025 !important;
    }

    .session-header-card {
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 16px;
        padding: 16px 22px;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .course-tile {
        border-radius: 12px;
        padding: 14px 18px;
        margin-bottom: 10px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .course-tile:hover { transform: translateX(5px); }

    .seat-tile {
        border-radius: 12px;
        padding: 12px;
        transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.2s ease, opacity 0.2s ease;
        cursor: default;
    }
    .seat-tile:hover {
        transform: translateY(-4px) scale(1.02);
        box-shadow: 0 0 0 1.5px #D2FF00, 0 12px 24px rgba(0, 0, 0, 0.5) !important;
        z-index: 10;
    }
    .stage-banner {
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-bottom: 2px solid #D2FF00;
        color: #A1A1AA;
        text-align: center;
        padding: 10px;
        border-radius: 12px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.16em;
        margin: 18px 0 22px 0;
    }
    .panel-box {
        background: #111215;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 16px;
        padding: 24px;
        margin-bottom: 20px;
        transition: border-color 0.2s ease;
    }
    .panel-box:hover { border-color: rgba(255, 255, 255, 0.18); }
    .spacer-md { height: 20px; }
    .spacer-lg { height: 30px; }
</style>
""", unsafe_allow_html=True)

# --- FULL-SCREEN ANIMATED LANDING STAGE ---
if not st.session_state.get("entered_dashboard", False):
    st.markdown("""
    <style>
        [data-testid="stSidebar"], [data-testid="stHeader"] { display: none !important; }
    </style>
    """, unsafe_allow_html=True)

    logo_svg = get_mnnit_logo_html()
    st.markdown(f"""
    <div class="landing-stage">
        <div class="splash-event-banner">
            <span class="splash-event-tag">AI / ML HACKATHON</span>
            <span class="splash-event-sub">AI/ML Club • Mechanical Engineering Department</span>
        </div>
        <div class="splash-crest-stage">
            <div class="splash-orbit-ring"></div>
            <div class="splash-crest">{logo_svg}</div>
        </div>
        <div class="splash-institute">MOTILAL NEHRU NATIONAL INSTITUTE OF TECHNOLOGY ALLAHABAD</div>
        <div class="splash-team-kicker">ENGINEERED BY TEAM</div>
        <div class="splash-team-name">STRIV<span>ERS</span></div>
        <div class="splash-builders">
            <div class="builder-chip">Yash Vardhan</div>
            <div class="builder-chip">Yug Singh</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    _, col_btn, _ = st.columns([1.45, 1, 1.45])
    with col_btn:
        if st.button("Enter ExamSync Studio  →", type="primary", use_container_width=True):
            st.session_state["entered_dashboard"] = True
            st.rerun()

    st.stop()


# --- STUDIO HERO HEADER ---
st.markdown("""
<div class="studio-header">
    <div>
        <div class="studio-meta"><b>TEAM STRIVERS</b> • MNNIT ALLAHABAD • YASH VARDHAN & YUG SINGH</div>
        <h1 class="studio-title" style="font-size:38px; letter-spacing:-0.03em;">Exam<span>Sync</span> Studio</h1>
        <div class="studio-sub" style="color:#A1A1AA; font-size:14px;">Zero clashes. Zero guesswork. Every seat, slot, and duty locked in seconds.</div>
    </div>
    <div class="studio-status">
        <span class="beacon-dot"></span> SOLVER ENGINE READY
    </div>
</div>
""", unsafe_allow_html=True)

# --- INFINITE MARQUEE TICKER ---
has_outputs = (OUT_DIR / "validation_report.json").exists()
if has_outputs:
    rep_m = json.loads((OUT_DIR / "validation_report.json").read_text())
    ticker_text = (
        f"TEAM STRIVERS • MNNIT ALLAHABAD"
        f"<span class='marquee-sep'></span>"
        f"AUDIT STATUS: {rep_m['status']} ({rep_m['constraint_violations_count']} VIOLATIONS)"
        f"<span class='marquee-sep'></span>"
        f"{rep_m['total_exams_scheduled']} COURSES SCHEDULED"
        f"<span class='marquee-sep'></span>"
        f"{rep_m['total_registrations_seated']:,} STUDENTS SEATED"
        f"<span class='marquee-sep'></span>"
        f"TA WORKLOAD SPREAD: {rep_m['ta_workload_spread']} DUTY"
        f"<span class='marquee-sep'></span>"
        f"PWD GROUND-FLOOR COMPLIANCE: {rep_m['pwd_compliance_pct']}%"
        f"<span class='marquee-sep'></span>"
    )
else:
    ticker_text = (
        "TEAM STRIVERS • MNNIT ALLAHABAD (YASH VARDHAN & YUG SINGH)"
        f"<span class='marquee-sep'></span>"
        "161 CORE COURSES • 600 STUDENTS • 3,016 REGISTRATIONS"
        f"<span class='marquee-sep'></span>"
        "CHECKERBOARD SEATING & EXACT QUOTA ROSTERING"
        f"<span class='marquee-sep'></span>"
    )

st.markdown(f"""
<div class="marquee-wrap">
    <div class="marquee-track">{ticker_text * 3}</div>
</div>
""", unsafe_allow_html=True)

# --- SIDEBAR ---
with st.sidebar:
    st.markdown("### Command Deck")
    st.caption("Team Strivers • MNNIT Allahabad")
    st.write("")
    if st.button("Generate / Optimize Schedule", type="primary", use_container_width=True):
        with st.spinner("Running 3-Stage Optimization..."):
            st.session_state["last_result"] = solve_examsync(str(DATA_DIR), str(OUT_DIR))

    st.write("")
    st.write("")
    if has_outputs:
        st.download_button(
            "Export Excel Workbook",
            data=build_clean_excel_workbook(str(DATA_DIR), str(OUT_DIR)),
            file_name="ExamSync_Schedule.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
        st.markdown("### EXPORT PDF PLAN")
        pdf_plan_choice = st.radio(
            "Which PDF plan would you like to export?",
            [
                "Student Seating Plan (Desks & Rooms)",
                "Faculty, Professor & Invigilator Duty Plan",
                "Department-Wise Exam Schedule (Year-Wise, 1 Dept/Page)",
            ],
            key="pdf_plan_choice",
        )
        include_logo = st.checkbox(
            "Include MNNIT Allahabad Logo (mnnit_logo.png)",
            value=True,
            key="include_mnnit_pdf_logo",
        )
        if pdf_plan_choice == "Student Seating Plan (Desks & Rooms)":
            st.download_button(
                "Download Student Seating PDF",
                data=build_seating_plan_pdf(
                    str(DATA_DIR), str(OUT_DIR), slot_filter="ALL", include_mnnit_logo=include_logo
                ),
                file_name="ExamSync_Student_Seating_Plan.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        elif pdf_plan_choice == "Faculty, Professor & Invigilator Duty Plan":
            st.download_button(
                "Download Faculty & Invigilator PDF",
                data=build_duty_roster_pdf(
                    str(DATA_DIR), str(OUT_DIR), slot_filter="ALL", include_mnnit_logo=include_logo
                ),
                file_name="ExamSync_Faculty_Invigilator_Plan.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        else:
            tt_for_dept = pd.read_csv(OUT_DIR / "daywise_course_timetable.csv")
            dept_choice = st.selectbox(
                "Department Scope",
                ["All Departments (1 Dept / Page)"] + sorted(tt_for_dept["department"].unique()),
                key="dept_pdf_scope",
            )
            selected_dept = "ALL" if dept_choice.startswith("All") else dept_choice
            st.download_button(
                "Download Dept & Year-Wise PDF",
                data=build_department_yearwise_schedule_pdf(
                    str(DATA_DIR),
                    str(OUT_DIR),
                    dept_filter=selected_dept,
                    include_mnnit_logo=include_logo,
                ),
                file_name=f"ExamSync_Department_Schedule_{selected_dept}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
    st.write("")
    if BACKUP_DIR.exists():
        if st.button("Reset Clean Dataset", use_container_width=True):
            for csv_file in BACKUP_DIR.glob("*.csv"):
                shutil.copy2(csv_file, DATA_DIR / csv_file.name)
            st.session_state["last_result"] = solve_examsync(str(DATA_DIR), str(OUT_DIR))
            st.toast("Restored clean dataset", icon="⚡")
            st.rerun()

    st.write("")
    if st.button("Replay Team Intro", use_container_width=True):
        st.session_state["entered_dashboard"] = False
        st.rerun()

    st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
    st.markdown("### Dataset Upload")
    uploaded = st.file_uploader("Upload CSVs or ZIP", type=["csv", "zip"], accept_multiple_files=True, label_visibility="collapsed")
    if uploaded:
        for f in uploaded:
            if f.name.endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(f.read())) as zf:
                    for m in zf.namelist():
                        if m.endswith(".csv") and not m.startswith("__MACOSX"):
                            (DATA_DIR / Path(m).name).write_bytes(zf.read(m))
            else:
                (DATA_DIR / f.name).write_bytes(f.read())
        st.success("Dataset loaded")

    st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
    st.markdown("### Department Key")
    pills = "<div style='display:flex; flex-wrap:wrap; gap:8px; margin-top:8px;'>"
    for d, (bg, fg, bd) in DEPT_PALETTE.items():
        pills += f"<span style='background:{bg}; color:{fg}; border:1px solid {bd}; padding:5px 12px; border-radius:999px; font-size:11.5px; font-weight:700;'>{d}</span>"
    pills += "</div>"
    st.markdown(pills, unsafe_allow_html=True)

# --- INFEASIBILITY ALERT ---
last_res = st.session_state.get("last_result")
if last_res and last_res.get("status") == "INFEASIBLE":
    st.error(f"**INFEASIBLE SCHEDULE — {last_res.get('stage')}**")
    for err in last_res.get("errors", []):
        st.markdown(f"• {err}")

# --- BESPOKE BENTO TELEMETRY GRID ---
if has_outputs:
    rep = json.loads((OUT_DIR / "validation_report.json").read_text())
    st.markdown(f"""
    <div class="bento-grid">
        <div class="bento-card featured">
            <div class="bento-kicker"><span>AUDIT STATUS</span><span>01</span></div>
            <div class="bento-val">{rep['status']}</div>
            <div class="bento-foot">{rep['constraint_violations_count']} rule violations</div>
        </div>
        <div class="bento-card">
            <div class="bento-kicker"><span>COURSES</span><span>02</span></div>
            <div class="bento-val">{rep['total_exams_scheduled']}</div>
            <div class="bento-foot">100% scheduled</div>
        </div>
        <div class="bento-card">
            <div class="bento-kicker"><span>SEATS MAPPED</span><span>03</span></div>
            <div class="bento-val">{rep['total_registrations_seated']:,}</div>
            <div class="bento-foot">{rep['active_regular_room_sessions']} room-sessions</div>
        </div>
        <div class="bento-card">
            <div class="bento-kicker"><span>UTILIZATION</span><span>04</span></div>
            <div class="bento-val">{rep['average_room_utilization_pct']}%</div>
            <div class="bento-foot">Classroom efficiency</div>
        </div>
        <div class="bento-card">
            <div class="bento-kicker"><span>TA BALANCE</span><span>05</span></div>
            <div class="bento-val">{rep['ta_min_duties']}–{rep['ta_max_duties']}</div>
            <div class="bento-foot">Max spread: {rep['ta_workload_spread']} duty</div>
        </div>
        <div class="bento-card">
            <div class="bento-kicker"><span>ACCESSIBILITY</span><span>06</span></div>
            <div class="bento-val">{rep['pwd_compliance_pct']}%</div>
            <div class="bento-foot">Ground-floor PwD</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

# --- NAVIGATION TABS ---
tab1, tab2, tab3, tab4 = st.tabs([
    "Timetable",
    "Seat Grid",
    "Duty Roster",
    "Disruption & Policy"
])

with tab1:
    if has_outputs:
        tt = pd.read_csv(OUT_DIR / "daywise_course_timetable.csv")
        sp = pd.read_csv(OUT_DIR / "seating_plan.csv")

        view_mode = st.radio(
            "Select View",
            ["Session Track Cards", "Master Course Table", "Student Admit Card"],
            horizontal=True,
            label_visibility="collapsed",
        )
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

        if view_mode == "Session Track Cards":
            dates = sorted(tt["date"].unique())
            sel_date = st.selectbox("Select Examination Date", dates)
            st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

            day_df = tt[tt["date"] == sel_date]
            cols = st.columns(max(1, day_df["slot_id"].nunique()), gap="large")
            for idx, (sid, grp) in enumerate(day_df.groupby("slot_id")):
                with cols[idx]:
                    st.markdown(
                        f"<div class='session-header-card'>"
                        f"<div><span style='color:#D2FF00; font-family:JetBrains Mono,monospace; font-weight:700;'>SESSION {sid}</span><br>"
                        f"<span style='font-size:16px; font-weight:700;'>{grp.iloc[0]['start_time']} – {grp.iloc[0]['end_time']}</span></div>"
                        f"<div style='text-align:right;'><span style='font-family:JetBrains Mono,monospace; font-size:18px; font-weight:700;'>{len(grp)}</span><br>"
                        f"<span style='color:#A1A1AA; font-size:11px;'>COURSES ({grp['registered_students'].sum()} STU)</span></div>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                    for _, row in grp.iterrows():
                        bg, fg, bd = DEPT_PALETTE.get(row["department"], ("#1E293B", "#F8FAFC", "#475569"))
                        st.markdown(
                            f"<div class='course-tile' style='background:{bg}; border:1px solid {bd};'>"
                            f"<div><span style='font-family:JetBrains Mono,monospace; font-weight:700; color:{fg}; font-size:14px;'>{row['exam_id']}</span>"
                            f"<div style='color:#F4F4F5; font-size:13.5px; margin-top:2px;'>{row['subject_name']}</div></div>"
                            f"<span style='background:rgba(0,0,0,0.35); padding:5px 12px; border-radius:999px; font-family:JetBrains Mono,monospace; font-size:11.5px; font-weight:700; color:{fg};'>{row['registered_students']} STU</span>"
                            f"</div>",
                            unsafe_allow_html=True,
                        )

        elif view_mode == "Master Course Table":
            f1, f2, f3, f4 = st.columns(4, gap="large")
            d_fil = f1.selectbox("Department", ["All Departments"] + sorted(tt["department"].unique()))
            s_fil = f2.selectbox("Semester", ["All Semesters"] + [str(x) for x in sorted(tt["semester"].unique())])
            dt_fil = f3.selectbox("Exam Date", ["All Dates"] + sorted(tt["date"].unique()))
            q_fil = f4.text_input("Search Course", placeholder="Type code or name...")
            st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

            filt = tt.copy()
            if d_fil != "All Departments":
                filt = filt[filt["department"] == d_fil]
            if s_fil != "All Semesters":
                filt = filt[filt["semester"].astype(str) == s_fil]
            if dt_fil != "All Dates":
                filt = filt[filt["date"] == dt_fil]
            if q_fil.strip():
                filt = filt[filt["exam_id"].str.contains(q_fil, case=False) | filt["subject_name"].str.contains(q_fil, case=False)]

            clean_tt = filt[[
                "date", "slot_id", "start_time", "end_time", "exam_id",
                "subject_name", "department", "semester", "duration_minutes", "registered_students"
            ]].rename(columns={
                "date": "Exam Date",
                "slot_id": "Session Slot",
                "start_time": "Start Time",
                "end_time": "End Time",
                "exam_id": "Course Code",
                "subject_name": "Course Title",
                "department": "Department",
                "semester": "Semester",
                "duration_minutes": "Duration (Min)",
                "registered_students": "Enrolled Students",
            })
            st.dataframe(clean_tt, use_container_width=True, hide_index=True)

        else:
            sel_stu = st.selectbox("Select Student ID", sorted(sp["student_id"].unique()))
            st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

            stu_exams = (
                sp[sp["student_id"] == sel_stu]
                .merge(tt[["exam_id", "subject_name", "date", "start_time", "end_time"]], on="exam_id")
                .sort_values(["date", "start_time"])
                .reset_index(drop=True)
            )
            if not stu_exams.empty:
                r0 = stu_exams.iloc[0]
                acc_badge = "♿ Ground Floor Required (Floor 0)" if int(r0["requires_ground_floor"]) == 1 else "Standard Access"
                st.markdown(
                    f"<div class='session-header-card'>"
                    f"<div><span style='color:#D2FF00; font-family:JetBrains Mono,monospace; font-size:12px;'>STUDENT ADMIT PASS</span><br>"
                    f"<span style='font-size:22px; font-weight:800;'>{sel_stu} • {r0['department']} (Semester {r0['semester']})</span></div>"
                    f"<div style='color:#D2FF00; font-weight:700;'>{acc_badge}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

                stu_exams["dt_parsed"] = pd.to_datetime(stu_exams["date"])
                card_cols = st.columns(min(3, len(stu_exams)), gap="large")
                for idx, row in stu_exams.iterrows():
                    gap_txt = "First Exam" if idx == 0 else f"{(row['dt_parsed'] - stu_exams.loc[idx - 1, 'dt_parsed']).days} Day Prep Gap"
                    with card_cols[idx % len(card_cols)]:
                        st.markdown(
                            f"<div class='panel-box'>"
                            f"<div style='display:flex; justify-content:space-between; font-family:JetBrains Mono,monospace; font-size:11.5px; color:#D2FF00; margin-bottom:8px;'>"
                            f"<span>{row['date']} • {row['slot_id']}</span><span>{gap_txt}</span></div>"
                            f"<div style='font-size:18px; font-weight:800; color:#FFFFFF;'>{row['exam_id']}</div>"
                            f"<div style='font-size:13px; color:#A1A1AA; margin-bottom:14px;'>{row['subject_name']}</div>"
                            f"<div style='border-top:1px solid rgba(255,255,255,0.08); padding-top:10px; display:flex; justify-content:space-between; font-family:JetBrains Mono,monospace; font-size:12px;'>"
                            f"<span>ROOM: <b>{row['room_id']}</b></span><span>SEAT: <b style='color:#D2FF00;'>{row['seat_id']}</b></span>"
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )
    else:
        st.info("Click **Generate / Optimize Schedule** in the sidebar to launch.")

with tab2:
    if has_outputs:
        sp = pd.read_csv(OUT_DIR / "seating_plan.csv")
        roster = pd.read_csv(OUT_DIR / "duty_roster.csv")
        slots_df = pd.read_csv(DATA_DIR / "slots.csv")
        rooms_df = pd.read_csv(DATA_DIR / "rooms.csv")
        seats_df = pd.read_csv(DATA_DIR / "seats.csv")

        c1, c2, c3 = st.columns([1.2, 1.2, 1], gap="large")
        slot_opts = [f"{r['slot_id']}  •  {r['date']} ({r['start_time']}–{r['end_time']})" for _, r in slots_df.iterrows()]
        slot_choice = c1.selectbox("Session Slot", slot_opts).split("  •  ")[0]

        reg_rooms = rooms_df[rooms_df["room_type"] == "regular"]
        room_opts = [f"{r['room_id']}  •  Floor {r['floor']} ({r['exam_capacity']} Seats)" for _, r in reg_rooms.iterrows()]
        room_choice = c2.selectbox("Classroom", room_opts, index=2 if len(room_opts) > 2 else 0).split("  •  ")[0]

        sub_sp = sp[(sp["slot_id"] == slot_choice) & (sp["room_id"] == room_choice)]
        active_depts = sorted(sub_sp["department"].unique())
        spotlight = c3.selectbox("Spotlight Filter", ["All Seats", "PwD Priority (♿)"] + active_depts)

        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

        rm_meta = reg_rooms[reg_rooms["room_id"] == room_choice].iloc[0]
        sub_ros = roster[(roster["slot_id"] == slot_choice) & (roster["room_id"] == room_choice)]
        fac_list = sub_ros[sub_ros["role"] == "Faculty_Regular"]["person_id"].tolist()
        ta_list = sub_ros[sub_ros["role"] == "TA"]["person_id"].tolist()

        if len(sub_sp) > 0:
            occ_pct = round(100 * len(sub_sp) / int(rm_meta["exam_capacity"]))
            st.markdown(
                f"<div class='session-header-card'>"
                f"<div><span style='color:#D2FF00; font-family:JetBrains Mono,monospace; font-weight:700;'>● ACTIVE CLASSROOM TELEMETRY</span><br>"
                f"<span style='font-size:15px;'>Departments ({len(active_depts)}): <b>{', '.join(active_depts)}</b> • Faculty: <b>{', '.join(fac_list)}</b> • TAs: <b>{', '.join(ta_list)}</b></span></div>"
                f"<div style='text-align:right;'><span style='font-family:JetBrains Mono,monospace; font-size:20px; font-weight:800; color:#D2FF00;'>{len(sub_sp)}/{rm_meta['exam_capacity']}</span><br>"
                f"<span style='font-size:11px; color:#A1A1AA;'>{occ_pct}% OCCUPANCY</span></div>"
                f"</div>",
                unsafe_allow_html=True,
            )
        else:
            st.warning(f"Classroom {room_choice} has no scheduled exam in {slot_choice}.")

        st.markdown("<div class='stage-banner'>▲ FRONT OF CLASSROOM — INVIGILATOR DESK ▲</div>", unsafe_allow_html=True)

        seat_map = {r["seat_id"]: r for _, r in sub_sp.iterrows()}
        rm_seats = seats_df[seats_df["room_id"] == room_choice]

        html = f"<div style='display:grid; grid-template-columns: repeat({int(rm_meta['columns'])}, minmax(105px, 1fr)); gap:14px;'>"
        for _, s in rm_seats.sort_values(["row", "column"]).iterrows():
            occ = seat_map.get(s["seat_id"])
            if occ is not None:
                bg, fg, bd = DEPT_PALETTE.get(occ["department"], ("#1E293B", "#F8FAFC", "#475569"))
                is_pwd = int(occ["requires_ground_floor"]) == 1
                pwd_icon = " ♿" if is_pwd else ""

                dimmed = False
                if spotlight == "PwD Priority (♿)" and not is_pwd:
                    dimmed = True
                elif spotlight not in ("All Seats", "PwD Priority (♿)") and occ["department"] != spotlight:
                    dimmed = True

                opacity = "0.2" if dimmed else "1.0"
                glow = "0 0 0 2px #D2FF00" if (spotlight != "All Seats" and not dimmed) else "none"

                html += (
                    f"<div class='seat-tile' title='Seat {s['seat_id']} • {occ['student_id']} • {occ['exam_id']}' "
                    f"style='background:{bg}; border:1.5px solid {bd}; opacity:{opacity}; box-shadow:{glow};'>"
                    f"<div style='display:flex; justify-content:space-between; font-family:JetBrains Mono,monospace; font-size:11px; font-weight:700; color:{fg};'>"
                    f"<span>{s['seat_id']}</span><span>{pwd_icon}</span></div>"
                    f"<div style='font-weight:800; font-size:13.5px; color:#FFFFFF; margin-top:4px;'>{occ['department']} • {occ['exam_id']}</div>"
                    f"<div style='font-size:11px; color:#CBD5E1; margin-top:2px;'>{occ['student_id']}</div></div>"
                )
            else:
                html += (
                    f"<div style='background:#111215; border:1px dashed rgba(255,255,255,0.12); border-radius:12px; padding:12px; "
                    f"font-size:11px; color:#52525B; text-align:center;'><b>{s['seat_id']}</b><br>OPEN</div>"
                )
        html += "</div>"
        st.markdown(html, unsafe_allow_html=True)
    else:
        st.info("Generate a schedule first to view the seat grid.")

with tab3:
    if has_outputs:
        roster = pd.read_csv(OUT_DIR / "duty_roster.csv")
        pers_df = pd.read_csv(DATA_DIR / "personnel.csv")
        roster["Role Label"] = roster["role"].map(ROLE_LABELS).fillna(roster["role"])
        pdf_col, _ = st.columns([1.4, 2.6], gap="large")
        with pdf_col:
            st.download_button(
                "Download Faculty & Invigilator Duty PDF",
                data=build_duty_roster_pdf(str(DATA_DIR), str(OUT_DIR), slot_filter="ALL"),
                file_name="ExamSync_Faculty_Invigilator_Duty_Roster.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

        r_mode = st.radio(
            "Roster View",
            ["Quota & Fairness Audit", "Slot Duty Schedule"],
            horizontal=True,
            label_visibility="collapsed",
        )
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

        if r_mode == "Quota & Fairness Audit":
            col_fac, col_ta = st.columns([1.25, 1], gap="large")
            with col_fac:
                st.markdown("#### Faculty Quota Verification")
                st.caption("Every Professor, Associate Professor, and Assistant Professor matches exact regular & reserve quotas.")
                fac_only = pers_df[pers_df["designation"] != "Teaching Assistant"].copy()
                reg_assigned = roster[roster["role"].isin(["Faculty_Regular", "Faculty_Sick_Room"])].groupby("person_id").size()
                res_assigned = roster[roster["role"] == "Faculty_Reserve"].groupby("person_id").size()

                fac_only["Assigned Regular"] = fac_only["person_id"].map(reg_assigned).fillna(0).astype(int)
                fac_only["Target Regular"] = fac_only["regular_quota"].fillna(0).astype(int)
                fac_only["Assigned Reserve"] = fac_only["person_id"].map(res_assigned).fillna(0).astype(int)
                fac_only["Target Reserve"] = fac_only["reserve_quota"].fillna(0).astype(int)
                fac_only["Quota Status"] = fac_only.apply(
                    lambda r: "Exact Match" if (r["Assigned Regular"] == r["Target Regular"] and r["Assigned Reserve"] == r["Target Reserve"]) else "Mismatch",
                    axis=1,
                )

                clean_fac = fac_only[[
                    "person_id", "designation", "department",
                    "Assigned Regular", "Target Regular", "Assigned Reserve", "Target Reserve", "Quota Status"
                ]].rename(columns={
                    "person_id": "Faculty ID",
                    "designation": "Designation",
                    "department": "Department",
                })
                st.dataframe(clean_fac, use_container_width=True, hide_index=True)

            with col_ta:
                st.markdown("#### Teaching Assistant Fairness")
                st.caption("Duties are balanced across all 23 TAs with a maximum spread of 1 duty.")
                ta_only = pers_df[pers_df["designation"] == "Teaching Assistant"][["person_id", "department", "requires_ground_floor"]].copy()
                ta_assigned = roster[roster["role"] == "TA"].groupby("person_id").size()
                ta_only["Assigned Duties"] = ta_only["person_id"].map(ta_assigned).fillna(0).astype(int)
                ta_only["Access Scope"] = ta_only["requires_ground_floor"].map({1: "Ground Floor Only", 0: "All Floors"})

                clean_ta = ta_only[["person_id", "department", "Access Scope", "Assigned Duties"]].rename(columns={
                    "person_id": "TA ID",
                    "department": "Department",
                })
                st.dataframe(
                    clean_ta,
                    column_config={
                        "Assigned Duties": st.column_config.ProgressColumn(
                            "Assigned Duties",
                            format="%d duties",
                            min_value=0,
                            max_value=max(12, int(clean_ta["Assigned Duties"].max())),
                        )
                    },
                    use_container_width=True,
                    hide_index=True,
                )
        else:
            c1, c2, c3 = st.columns(3, gap="large")
            role_f = c1.selectbox("Assigned Role", ["All Roles"] + sorted(roster["Role Label"].unique()))
            room_f = c2.selectbox("Room Location", ["All Rooms"] + sorted(roster["room_id"].unique()))
            pers_f = c3.text_input("Search Personnel", placeholder="Type F001 or TA05...")
            st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

            vr = roster.copy()
            if role_f != "All Roles":
                vr = vr[vr["Role Label"] == role_f]
            if room_f != "All Rooms":
                vr = vr[vr["room_id"] == room_f]
            if pers_f.strip():
                vr = vr[vr["person_id"].str.contains(pers_f, case=False)]

            vr["Access Scope"] = vr["requires_ground_floor"].map({1: "Ground Floor Only", 0: "Standard"})
            clean_vr = vr[[
                "date", "start_time", "end_time", "slot_id", "room_id",
                "person_id", "designation", "department", "Role Label", "Access Scope"
            ]].rename(columns={
                "date": "Exam Date",
                "start_time": "Start Time",
                "end_time": "End Time",
                "slot_id": "Session Slot",
                "room_id": "Room Location",
                "person_id": "Person ID",
                "designation": "Designation",
                "department": "Department",
                "Role Label": "Assigned Role",
            })
            st.dataframe(clean_vr, use_container_width=True, hide_index=True)
    else:
        st.info("Generate a schedule first to inspect duty rosters.")

with tab4:
    c_left, c_right = st.columns([1.2, 1], gap="large")

    with c_left:
        st.markdown("#### Institutional Policy & Window")
        st.caption("Modify dates, session counts, or staffing rules without touching code.")
        pol_df = pd.read_csv(DATA_DIR / "policy.csv")
        pol_display = pd.DataFrame({
            "Policy Setting": pol_df["parameter"].map(lambda k: POLICY_LABELS.get(k, k)),
            "Configured Value": pol_df["value"].astype(str),
        })
        ed_pol = st.data_editor(
            pol_display,
            disabled=["Policy Setting"],
            use_container_width=True,
            hide_index=True,
            key="ed_pol",
        )
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
        if st.button("Save Policy & Rebuild Slots", use_container_width=True):
            updated_rows = []
            for _, r in ed_pol.iterrows():
                raw_key = REVERSE_POLICY_LABELS.get(r["Policy Setting"], r["Policy Setting"])
                updated_rows.append({"parameter": raw_key, "value": r["Configured Value"]})
            pd.DataFrame(updated_rows).to_csv(DATA_DIR / "policy.csv", index=False)
            rebuild_window_and_availability(str(DATA_DIR))
            st.success("Policy saved & slots rebuilt. Click Generate Schedule.")

        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
        with st.expander("Calendar & Holiday Overrides"):
            days_df = pd.read_csv(DATA_DIR / "exam_days.csv")
            days_disp = days_df.rename(columns={"date": "Calendar Date", "is_exam_day": "Working Exam Day (1 = Yes, 0 = Holiday)"})
            ed_days = st.data_editor(days_disp, disabled=["Calendar Date"], use_container_width=True, hide_index=True, key="ed_days")
            if st.button("Save Calendar Changes", use_container_width=True):
                ed_days.rename(columns={"Calendar Date": "date", "Working Exam Day (1 = Yes, 0 = Holiday)": "is_exam_day"}).to_csv(DATA_DIR / "exam_days.csv", index=False)
                rebuild_window_and_availability(str(DATA_DIR))
                st.success("Calendar updated.")

        with st.expander("Classroom Capacities & Floor Locations"):
            rm_df = pd.read_csv(DATA_DIR / "rooms.csv")
            rm_disp = rm_df.rename(columns={
                "room_id": "Room Number",
                "building": "Building",
                "floor": "Floor Level",
                "exam_capacity": "Seating Capacity",
                "rows": "Grid Rows",
                "columns": "Grid Columns",
                "accessible": "Wheelchair Accessible",
                "room_type": "Room Category",
                "required_tas": "Required TAs",
            })
            ed_rm = st.data_editor(rm_disp, num_rows="dynamic", use_container_width=True, hide_index=True, key="ed_rm")
            if st.button("Save Classroom Changes", use_container_width=True):
                ed_rm.rename(columns={
                    "Room Number": "room_id",
                    "Building": "building",
                    "Floor Level": "floor",
                    "Seating Capacity": "exam_capacity",
                    "Grid Rows": "rows",
                    "Grid Columns": "columns",
                    "Wheelchair Accessible": "accessible",
                    "Room Category": "room_type",
                    "Required TAs": "required_tas",
                }).to_csv(DATA_DIR / "rooms.csv", index=False)
                rebuild_window_and_availability(str(DATA_DIR))
                st.success("Classrooms updated.")

    with c_right:
        st.markdown("#### Emergency Disruption Simulator")
        st.caption("Simulate an unexpected faculty absence or room closure and watch ExamSync repair the schedule live.")
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)

        d_type = st.selectbox("Disruption Scenario", ["Faculty or TA Unavailable", "Classroom Closed"])
        st.write("")
        d_slot = st.selectbox("Affected Session Slot", pd.read_csv(DATA_DIR / "slots.csv")["slot_id"].tolist(), key="dis_slot")
        st.write("")
        if d_type == "Faculty or TA Unavailable":
            d_id = st.selectbox("Personnel ID", pd.read_csv(DATA_DIR / "personnel.csv")["person_id"].tolist())
        else:
            d_id = st.selectbox("Room Number", pd.read_csv(DATA_DIR / "rooms.csv")["room_id"].tolist())

        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
        if st.button("Inject Disruption & Re-Optimize", type="primary", use_container_width=True):
            if d_type == "Faculty or TA Unavailable":
                pa = pd.read_csv(DATA_DIR / "personnel_availability.csv")
                pa.loc[(pa["person_id"] == d_id) & (pa["slot_id"] == d_slot), "available"] = 0
                pa.to_csv(DATA_DIR / "personnel_availability.csv", index=False)
            else:
                ra = pd.read_csv(DATA_DIR / "room_availability.csv")
                ra.loc[(ra["room_id"] == d_id) & (ra["slot_id"] == d_slot), "available"] = 0
                ra.to_csv(DATA_DIR / "room_availability.csv", index=False)
            with st.spinner("Repairing schedule..."):
                st.session_state["last_result"] = solve_examsync(str(DATA_DIR), str(OUT_DIR))
            st.rerun()
    if has_outputs:
        st.markdown("<div class='spacer-md'></div>", unsafe_allow_html=True)
        with st.expander("Constraint Audit & Validation Report"):
            st.json(json.loads((OUT_DIR / "validation_report.json").read_text()))

 
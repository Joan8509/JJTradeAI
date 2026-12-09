"""Lightweight REAL/home entry; no simulation analysis or pandas import."""
import streamlit as st
from operating_mode_page import selected_page,render_operating_mode

def _render_dashboard_visuals() -> None:
    background = 'app/static/trading-bull-candles-bg.png'
    st.markdown("""<style>
    [data-testid="stAppViewContainer"], [data-testid="stMain"] {background:transparent!important}
    .jj-dashboard-hero {padding:2rem 2.1rem;min-height:190px;display:flex;flex-direction:column;
        justify-content:center;border:1px solid #31517a;border-radius:20px;margin-bottom:1.3rem;
        background-color:#0c1a2d;background-size:cover;background-position:center right;
        box-shadow:0 18px 45px rgba(0,0,0,.25)}
    .jj-dashboard-hero .brand {color:#8dbfff;font-size:.75rem;font-weight:700;letter-spacing:.18em}
    .jj-dashboard-hero .name {color:#f4f8ff;font-size:2.6rem;font-weight:800;letter-spacing:-.04em;margin:.35rem 0}
    .jj-dashboard-hero .description {color:#c1d2e8;max-width:52%;font-size:1rem}
    [data-testid="stTabs"] [role="tablist"] {gap:.4rem;padding:.35rem;background:rgba(12,26,45,.94);
        border:1px solid #29405c;border-radius:12px;margin-bottom:1rem}
    [data-testid="stTabs"] [role="tab"] {border-radius:8px;color:#bacbe1;padding:.75rem 1rem}
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] {background:#18365d;color:#a9d0ff}
    [data-testid="stMetric"] {background:rgba(14,30,50,.95);border:1px solid #29405c;
        border-radius:14px;padding:1rem}
    [data-testid="stMetricValue"], [data-testid="stMetricValue"] > div {
        font-size:1.25rem!important;line-height:1.35!important;white-space:normal!important;
        overflow:visible!important;text-overflow:clip!important}
    [data-testid="stMetricLabel"] p {font-size:.78rem!important}

    [data-testid="stExpander"], [data-testid="stVerticalBlockBorderWrapper"] {
        background:rgba(12,26,45,.96);border-radius:14px}
    [data-testid="stButton"] button[kind="primary"] {background:#2563eb;border-radius:10px}
    @media(max-width:700px) {
        .jj-dashboard-hero {padding:1.4rem;min-height:160px;background-position:65% center}
        .jj-dashboard-hero .name {font-size:2rem}
        .jj-dashboard-hero .description {max-width:65%;font-size:.85rem}
        [data-testid="stTabs"] [role="tab"] {font-size:.8rem;white-space:nowrap}
    }
    </style>""", unsafe_allow_html=True)
    if background:
        st.markdown(f"""<style>
        .stApp {{background-image:linear-gradient(rgba(8,17,31,.86),rgba(8,17,31,.94)),url('{background}');
            background-size:cover;background-position:center right;background-attachment:fixed}}
        .jj-dashboard-hero {{background-image:linear-gradient(90deg,rgba(8,17,31,.96) 0%,
            rgba(8,17,31,.82) 38%,rgba(8,17,31,.08) 100%),url('{background}')}}
        </style>""", unsafe_allow_html=True)
    st.markdown("""<div class="jj-dashboard-hero"><div class="brand">BOLLINGER · 15 MINUTOS</div>
        <div class="name">JJTrade AI</div>
        <div class="description">Observa la salida. Revisa tu gráfico. Decide tu operación.</div></div>""",
        unsafe_allow_html=True)


def render_fast_entry():
    if selected_page(st.query_params)=='simulacion':return False
    st.set_page_config(page_title='JJTrade AI',page_icon='📈',layout='wide')
    from mobile_layout import MOBILE_STYLE
    st.markdown(MOBILE_STYLE, unsafe_allow_html=True)
    st.markdown("""<style>
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background-color: #08111f !important; color: #e8eef7 !important;
    }
    [data-testid="stHeader"] {background-color: #08111f !important;}
    [data-testid="stToolbar"] {display:none !important;}
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] h1, [data-testid="stMarkdownContainer"] h2,
    [data-testid="stMarkdownContainer"] h3, [data-testid="stMetricValue"],
    [data-testid="stMetricLabel"], [data-testid="stWidgetLabel"] {
        color: #e8eef7 !important;
    }
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
        color: #a8b8ce !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"] {border-color: #29405c !important;}
    </style>""", unsafe_allow_html=True)
    render_operating_mode(_render_dashboard_visuals)
    return True

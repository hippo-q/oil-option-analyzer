import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import date, datetime, timedelta
from scipy.stats import norm

# ==========================================
# 0. CONFIG & SETUP
# ==========================================
st.set_page_config(page_title="Pro Energy Option Analyzer", layout="wide")

if 'futures_curve' not in st.session_state:
    st.session_state.futures_curve = {"Dec 25": 70.00, "Jan 26": 69.50}

if 'portfolio' not in st.session_state:
    st.session_state.portfolio = []


# ==========================================
# 1. MATH ENGINE: BLACK-76
# ==========================================
def black_76_greeks(F, K, T, r, sigma, type_):
    if T <= 1e-5:
        intrinsic = max(0, F - K) if type_ == "Call" else max(0, K - F)
        return {"Price": intrinsic, "Delta": 0, "Gamma": 0, "Theta": 0, "Vega": 0}

    d1 = (np.log(F / K) + (0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    disc = np.exp(-r * T)

    if type_ == "Call":
        price = disc * (F * norm.cdf(d1) - K * norm.cdf(d2))
        delta = disc * norm.cdf(d1)
        theta = (F * sigma * disc * norm.pdf(d1)) / (2 * np.sqrt(T))
    else:
        price = disc * (K * norm.cdf(-d2) - F * norm.cdf(-d1))
        delta = -disc * norm.cdf(-d1)
        theta = (F * sigma * disc * norm.pdf(d1)) / (2 * np.sqrt(T))

    gamma = (disc * norm.pdf(d1)) / (F * sigma * np.sqrt(T))
    vega = F * disc * norm.pdf(d1) * np.sqrt(T)

    return {"Price": price, "Delta": delta, "Gamma": gamma, "Theta": -theta / 365.0, "Vega": vega / 100.0}


# ==========================================
# 2. SIDEBAR - CURVE & STRATEGIES
# ==========================================
with st.sidebar:
    st.title("🛢️ Strategy Builder")

    # --- FUTURES CURVE ---
    with st.expander("1. Futures Curve (Reference)", expanded=False):
        c_month, c_price = st.columns([1.5, 1])
        new_month = c_month.text_input("Month", value="Feb 26")
        new_price = c_price.number_input("Price", value=69.00, step=0.01)
        if st.button("Set Price"):
            st.session_state.futures_curve[new_month] = new_price
            st.rerun()
        st.dataframe(pd.DataFrame(list(st.session_state.futures_curve.items()), columns=["Month", "Price"]),
                     hide_index=True)

    st.divider()

    # --- SETTINGS ---
    multiplier = st.number_input("Multiplier", value=1000, help="Oil=1000")
    risk_free_rate = st.number_input("Risk-Free Rate (%)", value=4.5) / 100.0

    st.divider()

    # --- ADD POSITIONS ---
    st.header("2. Trade Entry")

    if not st.session_state.futures_curve:
        st.error("Define Curve first!")
        st.stop()

    # ENTRY MODE TOGGLE
    entry_mode = st.radio("Mode", ["Single Leg", "Strategy Wizard"], horizontal=True)

    # COMMON INPUTS
    p_month = st.selectbox("Underlying Contract", options=list(st.session_state.futures_curve.keys()))
    p_expiry = st.date_input("Expiry", value=date.today() + timedelta(days=30))
    p_iv = st.number_input("Est. IV (%)", 1.0, 500.0, 35.0) / 100.0

    # --- MODE A: SINGLE LEG ---
    if entry_mode == "Single Leg":
        with st.form("single_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            p_type = c1.selectbox("Type", ["Call", "Put", "Future"])
            p_side = c2.selectbox("Side", ["Long", "Short"])

            c3, c4 = st.columns(2)
            p_qty = c3.number_input("Qty", 1, 1000, 1)

            if p_type == "Future":
                p_strike = 0.0
            else:
                p_strike = c4.number_input("Strike", 0.0, 5000.0, 70.0)

            p_entry = st.number_input("Price", 0.0, 1000.0, 2.50)

            if st.form_submit_button("Add Leg"):
                st.session_state.portfolio.append({
                    "month": p_month, "type": p_type, "side": p_side,
                    "qty": p_qty, "strike": p_strike, "price": p_entry,
                    "expiry": p_expiry, "iv": p_iv
                })
                st.rerun()

    # --- MODE B: STRATEGY WIZARD ---
    else:
        # CONTROLS OUTSIDE THE FORM (To fix the update bug)
        strat_type = st.selectbox("Strategy Type", [
            "Vertical Spread", "Straddle", "Strangle", "Butterfly", "Iron Condor"
        ])

        # New: Allow Long or Shorting the Strategy
        strat_direction = st.radio("Strategy Direction", ["Long (Buy/Debit)", "Short (Sell/Credit)"], horizontal=True)
        is_long_strat = "Long" in strat_direction

        with st.form("strat_form", clear_on_submit=True):
            st.caption(f"Configuring: **{strat_direction} {strat_type}**")
            qty_strat = st.number_input("Sets (Quantity)", 1, 100, 1)
            new_legs = []

            # 1. VERTICAL SPREAD
            if strat_type == "Vertical Spread":
                v_type = st.selectbox("Class", ["Call", "Put"])
                c1, c2 = st.columns(2)
                k_low = c1.number_input("Lower Strike", value=65.0)
                k_high = c2.number_input("Higher Strike", value=75.0)

                c3, c4 = st.columns(2)
                p_low = c3.number_input(f"Price for {k_low}", value=2.50)
                p_high = c4.number_input(f"Price for {k_high}", value=1.00)

                submitted = st.form_submit_button("Add Vertical")
                if submitted:
                    if is_long_strat:
                        # Long Call Spread: Buy Low, Sell High
                        # Long Put Spread: Buy High, Sell Low (Standard Bull/Bear defs vary, using simple Directional)
                        # Let's standardize: Long Spread = Buy Closer to money, Sell further OTM?
                        # Simplest: "Long Spread" = Buy the 'Lower Strike' Call (Bull) or Buy 'Higher Strike' Put (Bear)?
                        # Let's stick to strict: Long Strategy = Debit.

                        if v_type == "Call":
                            # Bull Call Spread
                            new_legs.append({"side": "Long", "strike": k_low, "price": p_low})
                            new_legs.append({"side": "Short", "strike": k_high, "price": p_high})
                        else:
                            # Bear Put Spread (Long Put Spread)
                            new_legs.append({"side": "Long", "strike": k_high, "price": p_high})
                            new_legs.append({"side": "Short", "strike": k_low, "price": p_low})
                    else:
                        # Short Strategy (Credit)
                        if v_type == "Call":
                            # Bear Call Spread
                            new_legs.append({"side": "Short", "strike": k_low, "price": p_low})
                            new_legs.append({"side": "Long", "strike": k_high, "price": p_high})
                        else:
                            # Bull Put Spread (Short Put Spread)
                            new_legs.append({"side": "Short", "strike": k_high, "price": p_high})
                            new_legs.append({"side": "Long", "strike": k_low, "price": p_low})

                    for leg in new_legs:
                        st.session_state.portfolio.append({
                            "month": p_month, "type": v_type, "side": leg["side"], "qty": qty_strat,
                            "strike": leg["strike"], "price": leg["price"], "expiry": p_expiry, "iv": p_iv
                        })
                    st.rerun()

            # 2. STRADDLE
            elif strat_type == "Straddle":
                k_atm = st.number_input("ATM Strike", value=70.0)
                c1, c2 = st.columns(2)
                p_call = c1.number_input("Call Price", value=2.50)
                p_put = c2.number_input("Put Price", value=2.50)

                submitted = st.form_submit_button("Add Straddle")
                if submitted:
                    side = "Long" if is_long_strat else "Short"
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": "Call", "side": side, "qty": qty_strat, "strike": k_atm,
                         "price": p_call, "expiry": p_expiry, "iv": p_iv})
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": "Put", "side": side, "qty": qty_strat, "strike": k_atm,
                         "price": p_put, "expiry": p_expiry, "iv": p_iv})
                    st.rerun()

            # 3. STRANGLE
            elif strat_type == "Strangle":
                c1, c2 = st.columns(2)
                k_put = c1.number_input("Put Strike (Lower)", value=65.0)
                k_call = c2.number_input("Call Strike (Higher)", value=75.0)
                c3, c4 = st.columns(2)
                p_put = c3.number_input(f"Put Price", value=1.50)
                p_call = c4.number_input(f"Call Price", value=1.50)

                submitted = st.form_submit_button("Add Strangle")
                if submitted:
                    side = "Long" if is_long_strat else "Short"
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": "Put", "side": side, "qty": qty_strat, "strike": k_put,
                         "price": p_put, "expiry": p_expiry, "iv": p_iv})
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": "Call", "side": side, "qty": qty_strat, "strike": k_call,
                         "price": p_call, "expiry": p_expiry, "iv": p_iv})
                    st.rerun()

            # 4. BUTTERFLY
            elif strat_type == "Butterfly":
                bf_type = st.selectbox("Class", ["Call", "Put"])
                st.caption("1-2-1 Structure")
                k_mid = st.number_input("Center Strike", value=70.0)
                width = st.number_input("Wing Width", value=5.0)
                k_low = k_mid - width
                k_high = k_mid + width

                c1, c2, c3 = st.columns(3)
                p_low = c1.number_input(f"Price {k_low}", value=3.0)
                p_mid = c2.number_input(f"Price {k_mid}", value=1.5)
                p_high = c3.number_input(f"Price {k_high}", value=0.5)

                submitted = st.form_submit_button("Add Butterfly")
                if submitted:
                    # Long Strategy: Buy Wings, Sell Body
                    # Short Strategy: Sell Wings, Buy Body
                    side_wing = "Long" if is_long_strat else "Short"
                    side_body = "Short" if is_long_strat else "Long"

                    st.session_state.portfolio.append(
                        {"month": p_month, "type": bf_type, "side": side_wing, "qty": qty_strat, "strike": k_low,
                         "price": p_low, "expiry": p_expiry, "iv": p_iv})
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": bf_type, "side": side_body, "qty": qty_strat * 2, "strike": k_mid,
                         "price": p_mid, "expiry": p_expiry, "iv": p_iv})
                    st.session_state.portfolio.append(
                        {"month": p_month, "type": bf_type, "side": side_wing, "qty": qty_strat, "strike": k_high,
                         "price": p_high, "expiry": p_expiry, "iv": p_iv})
                    st.rerun()

            # 5. IRON CONDOR
            elif strat_type == "Iron Condor":
                st.caption("Auto-Calculates 4 Strikes based on Center & Widths")
                center = st.number_input("Center Price", value=70.0)
                body_width = st.number_input("Body Width (Distance between Inner Strikes)", value=4.0)
                wing_width = st.number_input("Wing Width (Protection)", value=4.0)

                k_put_short = center - (body_width / 2)  # 68
                k_call_short = center + (body_width / 2)  # 72
                k_put_long = k_put_short - wing_width  # 64
                k_call_long = k_call_short + wing_width  # 76

                st.markdown(f"**Strikes:** {k_put_long}P / {k_put_short}P -- {k_call_short}C / {k_call_long}C")

                c1, c2 = st.columns(2)
                # Ask for prices of the Spread components to make it easier
                price_put_wing = c1.number_input(f"Price {k_put_long}P", value=0.5)
                price_put_body = c1.number_input(f"Price {k_put_short}P", value=1.5)

                price_call_body = c2.number_input(f"Price {k_call_short}C", value=1.5)
                price_call_wing = c2.number_input(f"Price {k_call_long}C", value=0.5)

                submitted = st.form_submit_button("Add Iron Condor")
                if submitted:
                    # Short IC (Credit/Income): Sell Body, Buy Wings
                    # Long IC (Debit/Inverse): Buy Body, Sell Wings

                    if not is_long_strat:  # Standard Short Condor
                        # Puts
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Put", "side": "Long", "qty": qty_strat, "strike": k_put_long,
                             "price": price_put_wing, "expiry": p_expiry, "iv": p_iv})
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Put", "side": "Short", "qty": qty_strat, "strike": k_put_short,
                             "price": price_put_body, "expiry": p_expiry, "iv": p_iv})
                        # Calls
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Call", "side": "Short", "qty": qty_strat,
                             "strike": k_call_short, "price": price_call_body, "expiry": p_expiry, "iv": p_iv})
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Call", "side": "Long", "qty": qty_strat, "strike": k_call_long,
                             "price": price_call_wing, "expiry": p_expiry, "iv": p_iv})
                    else:  # Long Condor (Inverse)
                        # Puts
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Put", "side": "Short", "qty": qty_strat, "strike": k_put_long,
                             "price": price_put_wing, "expiry": p_expiry, "iv": p_iv})
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Put", "side": "Long", "qty": qty_strat, "strike": k_put_short,
                             "price": price_put_body, "expiry": p_expiry, "iv": p_iv})
                        # Calls
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Call", "side": "Long", "qty": qty_strat, "strike": k_call_short,
                             "price": price_call_body, "expiry": p_expiry, "iv": p_iv})
                        st.session_state.portfolio.append(
                            {"month": p_month, "type": "Call", "side": "Short", "qty": qty_strat, "strike": k_call_long,
                             "price": price_call_wing, "expiry": p_expiry, "iv": p_iv})
                    st.rerun()

    if st.session_state.portfolio:
        if st.button("Clear Portfolio"):
            st.session_state.portfolio = []
            st.rerun()

# ==========================================
# 3. DASHBOARD LOGIC (Standard Pro)
# ==========================================
st.title(f"🛢️ Pro Oil Option Manager (x{multiplier})")

if not st.session_state.portfolio:
    st.info("Add a position or use the Strategy Wizard in the sidebar.")
    st.stop()

today = date.today()
net_delta = 0
net_gamma = 0
net_theta = 0
net_vega = 0
portfolio_display = []

for pos in st.session_state.portfolio:
    direction = 1 if pos['side'] == 'Long' else -1
    qty = pos['qty']
    current_F = st.session_state.futures_curve.get(pos['month'], 0)

    if pos['type'] == 'Future':
        greeks = {"Price": current_F, "Delta": 1, "Gamma": 0, "Theta": 0, "Vega": 0}
        pnl = (current_F - pos['price']) * qty * direction * multiplier
    else:
        if today > pos['expiry']: continue
        T = (pos['expiry'] - today).days / 365.0
        if T < 0: T = 0
        greeks = black_76_greeks(current_F, pos['strike'], T, risk_free_rate, pos['iv'], pos['type'])
        pnl = (greeks['Price'] - pos['price']) * qty * direction * multiplier

    net_delta += greeks['Delta'] * qty * direction
    net_gamma += greeks['Gamma'] * qty * direction
    net_theta += greeks['Theta'] * qty * direction * multiplier
    net_vega += greeks['Vega'] * qty * direction * multiplier

    portfolio_display.append({
        "Contract": pos['month'],
        "Leg": f"{pos['side']} {pos['qty']} {pos['type']} {pos['strike']}" if pos['type'] != 'Future' else "Future",
        "P&L": round(pnl, 0),
        "Delta": round(greeks['Delta'] * qty * direction, 2),
        "Gamma": round(greeks['Gamma'] * qty * direction, 4),
        "Theta": round(greeks['Theta'] * qty * direction * multiplier, 1)
    })

c1, c2, c3, c4 = st.columns(4)
c1.metric("Net Delta", f"{net_delta:.2f}")
c2.metric("Net Gamma", f"{net_gamma:.4f}")
c3.metric("Net Theta", f"${net_theta:.0f}")
c4.metric("Net Vega", f"${net_vega:.0f}")

with st.expander("Positions", expanded=True):
    st.dataframe(pd.DataFrame(portfolio_display), use_container_width=True)

# VISUALIZATION TAB
tab1, tab2 = st.tabs(["📈 P&L Simulator", "⏳ Time Analysis"])


def get_pnl_simulation(p_list, curve_dict, shift_amount, date_sim):
    total_pnl = 0
    for p in p_list:
        direction = 1 if p['side'] == 'Long' else -1
        base_F = curve_dict.get(p['month'], 0)
        sim_F = base_F + shift_amount

        if p['type'] != 'Future':
            if date_sim > p['expiry']: continue

        if p['type'] == 'Future':
            val = (sim_F - p['price']) * direction * p['qty'] * multiplier
        else:
            T_sim = (p['expiry'] - date_sim).days / 365.0
            if T_sim < 0: T_sim = 0
            gr = black_76_greeks(sim_F, p['strike'], T_sim, risk_free_rate, p['iv'], p['type'])
            val = (gr['Price'] - p['price']) * direction * p['qty'] * multiplier
        total_pnl += val
    return total_pnl


with tab1:
    dates = [p['expiry'] for p in st.session_state.portfolio if p['type'] != 'Future']
    max_date = max(dates) if dates else today + timedelta(days=30)

    sim_date = st.slider("Date:", min_value=today, max_value=max_date, value=today, format="YYYY-MM-DD")
    shift_range = np.linspace(-20, 20, 200)
    y_sim = [get_pnl_simulation(st.session_state.portfolio, st.session_state.futures_curve, shift, sim_date) for shift
             in shift_range]
    y_final = [get_pnl_simulation(st.session_state.portfolio, st.session_state.futures_curve, shift, max_date) for shift
               in shift_range]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=shift_range, y=y_final, name="Expiry", line=dict(dash='dash', color='#FFD700', width=2)))
    fig.add_trace(go.Scatter(x=shift_range, y=y_sim, name="Now", line=dict(color='#1f77b4', width=3), fill='tozeroy'))
    fig.update_layout(title="P&L vs Market Move ($)", xaxis_title="Market Move ($)", yaxis_title="P&L ($)",
                      template="simple_white", height=500)
    st.plotly_chart(fig, use_container_width=True)
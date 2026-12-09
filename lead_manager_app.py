import calendar
from datetime import date, datetime, time
from io import BytesIO
import sqlite3
import pandas as pd
import streamlit as st

DB_PATH = "leads_prospects.db"

LEAD_SOURCES = ["Select Source", "Website", "Self-Source", "Social Media"]
INTERESTED_PRODUCTS = [
    "Equity + MF",
    "Investiger",
    "MTF",
    "Commodity",
    "Loans",
    "Only MF",
    "Gift City",
]
LEAD_STATUSES = [
    "New",
    "Contacted",
    "Appointment Scheduled",
    "Converted",
    "Closed",
]
APPT_STATUSES = ["Scheduled", "Completed", "Rescheduled", "Cancelled"]


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT,
            mobile TEXT NOT NULL,
            location TEXT,
            lead_source TEXT,
            interested_products TEXT,
            status TEXT DEFAULT 'New',
            created_at TEXT NOT NULL,
            notes TEXT DEFAULT ''
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            appt_date TEXT NOT NULL,
            appt_time TEXT NOT NULL,
            mode TEXT DEFAULT 'Call',
            status TEXT DEFAULT 'Scheduled',
            agenda TEXT DEFAULT '',
            FOREIGN KEY (lead_id) REFERENCES leads (id)
        )
        """
    )
    conn.commit()

    # Seed initial sowmiya schedule item if tables are completely empty
    lead_count = cur.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    appt_count = cur.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    if lead_count == 0 and appt_count == 0:
        cur.execute(
            """
            INSERT INTO leads (
                name, email, mobile, location, lead_source,
                interested_products, status, created_at, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Appointment Scheduled', ?, ?)
            """,
            (
                "Sowmiya",
                "",
                "9000000000",
                "Vaniyambadi",
                "Self-Source",
                "Equity + MF",
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "Seeded from OneView My Schedule (Dec 24, 2026)",
            ),
        )
        seeded_lead_id = cur.lastrowid
        cur.execute(
            """
            INSERT INTO appointments (lead_id, appt_date, appt_time, mode, status, agenda)
            VALUES (?, '2026-12-24', '18:24', 'Call', 'Scheduled', 'Client consultation')
            """,
            (seeded_lead_id,),
        )
        conn.commit()

    conn.close()


def add_lead(name, email, mobile, location, lead_source, products, notes=""):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO leads (
            name, email, mobile, location, lead_source,
            interested_products, status, created_at, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, 'New', ?, ?)
        """,
        (
            name.strip(),
            email.strip(),
            mobile.strip(),
            location.strip(),
            lead_source,
            ", ".join(products),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            notes.strip(),
        ),
    )
    conn.commit()
    conn.close()


def load_leads_df():
    conn = get_conn()
    df = pd.read_sql_query("SELECT * FROM leads ORDER BY id DESC", conn)
    conn.close()
    if df.empty:
        return df
    created_dt = pd.to_datetime(df["created_at"])
    today_dt = pd.Timestamp.now().normalize()
    df["age_days"] = (today_dt - created_dt.dt.normalize()).dt.days.clip(lower=0)
    df["age_bucket"] = pd.cut(
        df["age_days"],
        bins=[-1, 3, 7, 15, 10000],
        labels=["0-3 Days", "4-7 Days", "8-15 Days", "15+ Days"],
    )
    return df


def update_lead_status(lead_id, new_status, notes):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE leads SET status = ?, notes = ? WHERE id = ?",
        (new_status, notes.strip(), lead_id),
    )
    conn.commit()
    conn.close()


def add_appointment(lead_id, appt_date, appt_time, mode, status, agenda):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO appointments (lead_id, appt_date, appt_time, mode, status, agenda)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            lead_id,
            appt_date.isoformat(),
            appt_time.strftime("%H:%M"),
            mode,
            status,
            agenda.strip(),
        ),
    )
    if status == "Scheduled":
        cur.execute(
            "UPDATE leads SET status = 'Appointment Scheduled' WHERE id = ? AND status IN ('New', 'Contacted')",
            (lead_id,),
        )
    conn.commit()
    conn.close()


def load_appointments_df():
    conn = get_conn()
    query = """
        SELECT
            a.id AS appt_id,
            a.lead_id,
            l.name AS lead_name,
            l.mobile AS lead_mobile,
            l.location AS lead_location,
            l.interested_products,
            a.appt_date,
            a.appt_time,
            a.mode,
            a.status,
            a.agenda
        FROM appointments a
        JOIN leads l ON a.lead_id = l.id
        ORDER BY a.appt_date ASC, a.appt_time ASC
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    if df.empty:
        return df

    now_ts = pd.Timestamp.now()
    appt_dt = pd.to_datetime(
        df["appt_date"] + " " + df["appt_time"],
        format="%Y-%m-%d %H:%M",
        errors="coerce",
    )
    df["appt_datetime"] = appt_dt
    df["is_overdue"] = (appt_dt < now_ts) & (
        df["status"].isin(["Scheduled", "Rescheduled"])
    )
    delta = now_ts - appt_dt
    df["overdue_days"] = (delta.dt.total_seconds() / 86400.0).apply(
        lambda x: round(x, 1) if pd.notna(x) and x > 0 else 0.0
    )
    return df


def update_appointment_status(appt_id, new_status):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE appointments SET status = ? WHERE id = ?",
        (new_status, appt_id),
    )
    conn.commit()
    conn.close()


def to_csv_bytes(df):
    export_df = df.copy()
    for col in export_df.select_dtypes(include=["category"]).columns:
        export_df[col] = export_df[col].astype(str)
    return export_df.to_csv(index=False).encode("utf-8-sig")


def to_excel_bytes(df, sheet_name="Report"):
    export_df = df.copy()
    for col in export_df.select_dtypes(include=["category"]).columns:
        export_df[col] = export_df[col].astype(str)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        export_df.to_excel(writer, index=False, sheet_name=sheet_name[:31])
    output.seek(0)
    return output.getvalue()


def render_export_buttons(df, base_filename, sheet_name, key_prefix):
    today_str = date.today().isoformat()
    col_csv, col_xlsx, _ = st.columns([1.2, 1.2, 3.6])
    with col_csv:
        st.download_button(
            label="Export CSV",
            data=to_csv_bytes(df),
            file_name=f"{base_filename}_{today_str}.csv",
            mime="text/csv",
            key=f"{key_prefix}_csv",
            disabled=df.empty,
        )
    with col_xlsx:
        st.download_button(
            label="Export Excel",
            data=to_excel_bytes(df, sheet_name=sheet_name),
            file_name=f"{base_filename}_{today_str}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"{key_prefix}_xlsx",
            disabled=df.empty,
        )


def render_add_new_lead():
    st.subheader("Add New Lead")

    if "form_reset_counter" not in st.session_state:
        st.session_state.form_reset_counter = 0

    rc = st.session_state.form_reset_counter

    with st.form(f"add_new_lead_form_{rc}", clear_on_submit=False):
        col1, col2, col3 = st.columns(3)
        with col1:
            name = st.text_input("Name *", key=f"name_{rc}")
        with col2:
            email = st.text_input("Email ID", key=f"email_{rc}")
        with col3:
            mobile = st.text_input("Mobile *", key=f"mobile_{rc}")

        col4, col5 = st.columns(2)
        with col4:
            location = st.text_input("Location", key=f"location_{rc}")
        with col5:
            lead_source = st.selectbox("Lead Source", LEAD_SOURCES, key=f"source_{rc}")

        st.markdown("**Interested Products**")
        selected_products = []
        prod_cols = st.columns(4)
        for idx, prod in enumerate(INTERESTED_PRODUCTS):
            with prod_cols[idx % 4]:
                if st.checkbox(prod, key=f"prod_{prod}_{rc}"):
                    selected_products.append(prod)

        notes = st.text_input("Initial Notes (Optional)", key=f"notes_{rc}")

        btn_save, btn_reset = st.columns([1, 1])
        save_clicked = btn_save.form_submit_button("Save", type="primary")
        reset_clicked = btn_reset.form_submit_button("Reset")

        if save_clicked:
            if not name.strip() or not mobile.strip():
                st.error("Please enter both Name and Mobile number.")
            elif lead_source == "Select Source":
                st.warning("Please select a Lead Source.")
            else:
                add_lead(
                    name=name,
                    email=email,
                    mobile=mobile,
                    location=location,
                    lead_source=lead_source,
                    products=selected_products,
                    notes=notes,
                )
                st.success(f"Saved lead: {name.strip()} ({mobile.strip()})")
                st.session_state.form_reset_counter += 1
                st.rerun()

        if reset_clicked:
            st.session_state.form_reset_counter += 1
            st.rerun()

    st.divider()
    st.markdown("#### Upload Bulk Leads (CSV)")
    uploaded_csv = st.file_uploader(
        "CSV columns supported: name, email, mobile, location, lead_source, interested_products, notes",
        type=["csv"],
    )
    if uploaded_csv is not None:
        bulk_df = pd.read_csv(uploaded_csv)
        st.dataframe(bulk_df.head(10), use_container_width=True)
        if st.button("Import All Rows"):
            imported = 0
            for _, row in bulk_df.iterrows():
                r_name = str(row.get("name", "")).strip()
                r_mobile = str(row.get("mobile", "")).strip()
                if r_name and r_mobile:
                    prods_raw = str(row.get("interested_products", ""))
                    prods = [p.strip() for p in prods_raw.split(",") if p.strip()]
                    add_lead(
                        name=r_name,
                        email=str(row.get("email", "")),
                        mobile=r_mobile,
                        location=str(row.get("location", "")),
                        lead_source=str(row.get("lead_source", "Self-Source")),
                        products=prods,
                        notes=str(row.get("notes", "")),
                    )
                    imported += 1
            st.success(f"Imported {imported} leads into database.")
            st.rerun()


def render_ageing_report(leads_df):
    st.subheader("Ageing Report")
    if leads_df.empty:
        st.info("No leads available yet. Add a lead under 'Add New Lead' first.")
        return

    active_df = leads_df[~leads_df["status"].isin(["Converted", "Closed"])].copy()
    if active_df.empty:
        st.info("All leads are marked Converted or Closed.")
        return

    c1, c2, c3, c4 = st.columns(4)
    buckets = ["0-3 Days", "4-7 Days", "8-15 Days", "15+ Days"]
    for col, bkt in zip([c1, c2, c3, c4], buckets):
        cnt = int((active_df["age_bucket"] == bkt).sum())
        col.metric(bkt, cnt)

    st.bar_chart(active_df["age_bucket"].value_counts().reindex(buckets, fill_value=0))

    selected_bucket = st.selectbox("Filter by Ageing Bucket", ["All"] + buckets)
    raw_view = (
        active_df
        if selected_bucket == "All"
        else active_df[active_df["age_bucket"] == selected_bucket]
    )
    view_df = raw_view[
        [
            "id",
            "name",
            "mobile",
            "location",
            "lead_source",
            "interested_products",
            "status",
            "age_days",
            "age_bucket",
        ]
    ].sort_values(by="age_days", ascending=False)

    render_export_buttons(
        df=view_df,
        base_filename="ageing_report",
        sheet_name="Ageing Report",
        key_prefix="ageing_export",
    )
    st.dataframe(view_df, use_container_width=True)


def render_my_leads(leads_df):
    st.subheader("My Leads")
    if leads_df.empty:
        st.info("No leads found. Add new leads to populate your pipeline.")
        return

    f1, f2, f3 = st.columns(3)
    status_filter = f1.multiselect("Status", LEAD_STATUSES, default=LEAD_STATUSES)
    source_options = sorted(leads_df["lead_source"].dropna().unique().tolist())
    source_filter = f2.multiselect("Lead Source", source_options, default=source_options)
    search_q = f3.text_input("Search Name / Mobile / Location")

    filtered = leads_df.copy()
    if status_filter:
        filtered = filtered[filtered["status"].isin(status_filter)]
    if source_filter:
        filtered = filtered[filtered["lead_source"].isin(source_filter)]
    if search_q.strip():
        q = search_q.strip().lower()
        mask = (
            filtered["name"].str.lower().str.contains(q, na=False)
            | filtered["mobile"].str.lower().str.contains(q, na=False)
            | filtered["location"].str.lower().str.contains(q, na=False)
        )
        filtered = filtered[mask]

    leads_view_df = filtered[
        [
            "id",
            "name",
            "email",
            "mobile",
            "location",
            "lead_source",
            "interested_products",
            "status",
            "age_days",
            "notes",
        ]
    ]

    render_export_buttons(
        df=leads_view_df,
        base_filename="my_leads",
        sheet_name="My Leads",
        key_prefix="my_leads_export",
    )
    st.dataframe(leads_view_df, use_container_width=True)

    st.markdown("#### Quick Status & Notes Update")
    lead_options = {
        f"#{row['id']} - {row['name']} ({row['mobile']}) [{row['status']}]": row
        for _, row in leads_df.iterrows()
    }
    chosen_label = st.selectbox("Select Lead", list(lead_options.keys()))
    chosen_row = lead_options[chosen_label]

    u1, u2 = st.columns(2)
    curr_idx = (
        LEAD_STATUSES.index(chosen_row["status"])
        if chosen_row["status"] in LEAD_STATUSES
        else 0
    )
    new_status = u1.selectbox("Update Status", LEAD_STATUSES, index=curr_idx)
    updated_notes = u2.text_input("Follow-up Notes", value=chosen_row["notes"] or "")

    if st.button("Update Lead"):
        update_lead_status(int(chosen_row["id"]), new_status, updated_notes)
        st.success("Lead updated.")
        st.rerun()


def render_schedule_calendar(appt_df):
    st.markdown("#### My Schedule Calendar")
    today = date.today()
    c1, c2 = st.columns(2)
    sel_year = c1.number_input(
        "Year", min_value=2024, max_value=2035, value=today.year, step=1
    )
    sel_month = c2.selectbox(
        "Month",
        list(range(1, 13)),
        index=today.month - 1,
        format_func=lambda m: calendar.month_name[m],
    )

    events_by_day = {}
    if not appt_df.empty:
        for _, r in appt_df.iterrows():
            d_str = str(r["appt_date"])
            if d_str.startswith(f"{int(sel_year):04d}-{int(sel_month):02d}-"):
                day_num = int(d_str.split("-")[2])
                events_by_day.setdefault(day_num, []).append(
                    f"{r['appt_time']} {r['lead_name']} ({r['status']})"
                )

    cal_obj = calendar.Calendar(firstweekday=6)  # Sunday first, matching OneView
    month_weeks = cal_obj.monthdayscalendar(int(sel_year), int(sel_month))

    grid_rows = []
    for week in month_weeks:
        row_dict = {}
        for idx, day_num in enumerate(["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]):
            d_val = week[idx]
            if d_val == 0:
                row_dict[day_num] = ""
            else:
                ev_list = events_by_day.get(d_val, [])
                if ev_list:
                    row_dict[day_num] = f"{d_val}\n• " + "\n• ".join(ev_list)
                else:
                    row_dict[day_num] = str(d_val)
        grid_rows.append(row_dict)

    st.dataframe(pd.DataFrame(grid_rows), use_container_width=True, hide_index=True)

    schedule_cols = [
        "appt_id",
        "appt_date",
        "appt_time",
        "lead_name",
        "lead_mobile",
        "lead_location",
        "mode",
        "status",
        "agenda",
        "is_overdue",
    ]
    schedule_view = appt_df[schedule_cols] if not appt_df.empty else pd.DataFrame(columns=schedule_cols)
    render_export_buttons(
        df=schedule_view,
        base_filename="my_schedule",
        sheet_name="My Schedule",
        key_prefix="my_schedule_export",
    )
    if not appt_df.empty:
        st.dataframe(schedule_view, use_container_width=True)


def render_overdue_meetings(appt_df):
    st.markdown("#### Overdue Meetings")
    if appt_df.empty:
        st.info("No appointments found.")
        return

    overdue_df = appt_df[appt_df["is_overdue"]].copy()
    if overdue_df.empty:
        st.success("No overdue meetings right now.")
        return

    st.warning(f"You have {len(overdue_df)} overdue meeting(s) requiring follow-up.")
    overdue_cols = [
        "appt_id",
        "lead_name",
        "lead_mobile",
        "lead_location",
        "interested_products",
        "appt_date",
        "appt_time",
        "overdue_days",
        "mode",
        "status",
        "agenda",
    ]
    overdue_view = overdue_df[overdue_cols].sort_values(by="overdue_days", ascending=False)

    render_export_buttons(
        df=overdue_view,
        base_filename="overdue_meetings",
        sheet_name="Overdue Meetings",
        key_prefix="overdue_meetings_export",
    )
    st.dataframe(overdue_view, use_container_width=True)


def render_my_appointments(leads_df):
    st.subheader("My Appointments")
    if leads_df.empty:
        st.info("Add a lead first before scheduling an appointment.")
        return

    appt_df = load_appointments_df()
    overdue_count = int(appt_df["is_overdue"].sum()) if not appt_df.empty else 0
    total_count = len(appt_df)

    m1, m2, m3 = st.columns(3)
    m1.metric("Total Appointments", total_count)
    m2.metric("Overdue Meetings", overdue_count)
    upcoming_count = (
        int((~appt_df["is_overdue"] & appt_df["status"].isin(["Scheduled", "Rescheduled"])).sum())
        if not appt_df.empty
        else 0
    )
    m3.metric("Upcoming Open", upcoming_count)

    tab_cal, tab_overdue, tab_book = st.tabs(
        ["1) My Schedule Calendar", "2) Overdue Meetings", "Book / Update Appointment"]
    )

    with tab_cal:
        render_schedule_calendar(appt_df)

    with tab_overdue:
        render_overdue_meetings(appt_df)

    with tab_book:
        with st.form("schedule_appointment_form"):
            lead_map = {
                f"#{row['id']} - {row['name']} ({row['mobile']})": int(row["id"])
                for _, row in leads_df.iterrows()
            }
            c1, c2, c3 = st.columns(3)
            selected_lead_label = c1.selectbox("Lead", list(lead_map.keys()))
            appt_date = c2.date_input("Appointment Date", value=date.today())
            appt_time = c3.time_input("Appointment Time", value=time(10, 30))

            c4, c5 = st.columns(2)
            mode = c4.selectbox("Meeting Mode", ["Call", "In-Person", "Video / Meet"])
            status = c5.selectbox("Appointment Status", APPT_STATUSES)
            agenda = st.text_input("Agenda / Product Discussion")

            if st.form_submit_button("Book Appointment", type="primary"):
                add_appointment(
                    lead_id=lead_map[selected_lead_label],
                    appt_date=appt_date,
                    appt_time=appt_time,
                    mode=mode,
                    status=status,
                    agenda=agenda,
                )
                st.success("Appointment booked.")
                st.rerun()

        if not appt_df.empty:
            st.divider()
            appt_labels = {
                f"Appt #{r['appt_id']} | {r['appt_date']} {r['appt_time']} - {r['lead_name']} [{r['status']}]": int(
                    r["appt_id"]
                )
                for _, r in appt_df.iterrows()
            }
            sel_appt = st.selectbox("Update Appointment Status", list(appt_labels.keys()))
            new_appt_status = st.selectbox("New Status", APPT_STATUSES)
            if st.button("Save Appointment Status"):
                update_appointment_status(appt_labels[sel_appt], new_appt_status)
                st.success("Appointment status updated.")
                st.rerun()


def main():
    st.set_page_config(page_title="Leads & Prospects Manager", layout="wide")
    init_db()

    st.title("Leads & Prospects")
    module = st.sidebar.radio(
        "Leads & Prospects",
        ["Add New Lead", "Ageing Report", "My Leads", "My Appointments"],
    )

    leads_df = load_leads_df()

    if module == "Add New Lead":
        render_add_new_lead()
    elif module == "Ageing Report":
        render_ageing_report(leads_df)
    elif module == "My Leads":
        render_my_leads(leads_df)
    elif module == "My Appointments":
        render_my_appointments(leads_df)


if __name__ == "__main__":
    main()
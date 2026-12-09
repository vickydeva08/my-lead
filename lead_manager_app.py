from datetime import date, datetime, time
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
    view_df = (
        active_df
        if selected_bucket == "All"
        else active_df[active_df["age_bucket"] == selected_bucket]
    )
    st.dataframe(
        view_df[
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
        ].sort_values(by="age_days", ascending=False),
        use_container_width=True,
    )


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

    st.dataframe(
        filtered[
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
        ],
        use_container_width=True,
    )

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


def render_my_appointments(leads_df):
    st.subheader("My Appointments")
    if leads_df.empty:
        st.info("Add a lead first before scheduling an appointment.")
        return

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
        status = c5.selectbox(
            "Appointment Status", ["Scheduled", "Completed", "Rescheduled", "Cancelled"]
        )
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

    st.divider()
    appt_df = load_appointments_df()
    if appt_df.empty:
        st.info("No appointments scheduled yet.")
        return

    st.dataframe(appt_df, use_container_width=True)

    appt_labels = {
        f"Appt #{r['appt_id']} | {r['appt_date']} {r['appt_time']} - {r['lead_name']} [{r['status']}]": int(
            r["appt_id"]
        )
        for _, r in appt_df.iterrows()
    }
    sel_appt = st.selectbox("Update Appointment Status", list(appt_labels.keys()))
    new_appt_status = st.selectbox(
        "New Status", ["Scheduled", "Completed", "Rescheduled", "Cancelled"]
    )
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
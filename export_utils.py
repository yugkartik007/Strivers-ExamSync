import io
import json
from pathlib import Path
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BASE_DIR = Path(__file__).resolve().parent

ROLE_CLEAN = {
    "Faculty_Regular": "Regular Invigilator",
    "Faculty_Sick_Room": "Sick-Room Invigilator",
    "Faculty_Reserve": "Reserve Invigilator",
    "TA": "Teaching Assistant",
}

DEPT_PDF_COLORS = {
    "CSE": colors.HexColor("#DBEAFE"),
    "IT":  colors.HexColor("#E0E7FF"),
    "ECE": colors.HexColor("#D1FAE5"),
    "EE":  colors.HexColor("#FEF3C7"),
    "ME":  colors.HexColor("#FFE4E6"),
    "CE":  colors.HexColor("#F3E8FF"),
    "CH":  colors.HexColor("#CFFAFE"),
    "BT":  colors.HexColor("#ECFCCB"),
}


def _get_mnnit_pdf_logo(width_mm: float = 14, height_mm: float = 14):
    candidates = [
        BASE_DIR / "mnnit_logo.png",
        Path("mnnit_logo.png"),
        BASE_DIR / "mnnit_logo.jpg",
        Path("mnnit_logo.jpg"),
    ]
    for p in candidates:
        if p.exists():
            img = Image(str(p), width=width_mm * mm, height=height_mm * mm)
            img.hAlign = "CENTER"
            return img
    return None


def build_seating_plan_pdf(
    data_dir: str,
    out_dir: str,
    slot_filter: str = "ALL",
    include_mnnit_logo: bool = True,
) -> bytes:
    d_path, o_path = Path(data_dir), Path(out_dir)
    slots_df = pd.read_csv(d_path / "slots.csv")
    rooms_df = pd.read_csv(d_path / "rooms.csv")
    seating_df = pd.read_csv(o_path / "seating_plan.csv")
    roster_df = pd.read_csv(o_path / "duty_roster.csv")

    if slot_filter != "ALL":
        seating_df = seating_df[seating_df["slot_id"] == slot_filter]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=9 * mm,
        bottomMargin=9 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "NoticeTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=14,
        alignment=1,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=3,
    )
    meta_style = ParagraphStyle(
        "NoticeMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1E293B"),
    )
    cell_style = ParagraphStyle(
        "SeatCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.2,
        leading=8.8,
        alignment=1,
    )

    story = []
    slot_lookup = slots_df.set_index("slot_id").to_dict(orient="index")
    room_lookup = rooms_df.set_index("room_id").to_dict(orient="index")

    active_pairs = (
        seating_df[["slot_id", "room_id"]]
        .drop_duplicates()
        .sort_values(["slot_id", "room_id"])
        .itertuples(index=False)
    )

    for page_idx, (sid, rid) in enumerate(active_pairs):
        if page_idx > 0:
            story.append(PageBreak())

        s_info = slot_lookup[sid]
        r_info = room_lookup[rid]
        sub_sp = seating_df[(seating_df["slot_id"] == sid) & (seating_df["room_id"] == rid)]
        sub_ros = roster_df[(roster_df["slot_id"] == sid) & (roster_df["room_id"] == rid)]

        fac_names = ", ".join(sub_ros[sub_ros["role"] == "Faculty_Regular"]["person_id"].tolist()) or "Assigned"
        ta_names = ", ".join(sub_ros[sub_ros["role"] == "TA"]["person_id"].tolist()) or "Assigned"

        banner_text = (
            f"End Semester Examination Seating Plan — Session {sid} ({s_info['date']}) "
            f" |  Time: {s_info['start_time']} to {s_info['end_time']}"
        )
        logo_img = _get_mnnit_pdf_logo(13, 13) if include_mnnit_logo else None
        if logo_img is not None:
            banner_tbl = Table(
                [[logo_img, Paragraph(banner_text, title_style)]],
                colWidths=[16 * mm, 261 * mm],
            )
            banner_tbl.setStyle(
                TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ])
            )
            story.append(banner_tbl)
        else:
            story.append(Paragraph(banner_text, title_style))

        cohort_summaries = []
        for (dept, sem), grp in sub_sp.groupby(["department", "semester"]):
            stus = sorted(grp["student_id"].tolist())
            rng = f"{stus[0]} – {stus[-1]}" if len(stus) > 1 else stus[0]
            cohort_summaries.append(f"<b>{dept} (Sem {sem}):</b> {rng} = <b>{len(stus)}</b>")

        header_table_data = [
            [
                Paragraph(f"<b>Room No.:</b> {rid} (Floor {r_info['floor']}, {r_info['building']})", meta_style),
                Paragraph(f"<b>Occupied:</b> {len(sub_sp)} / {r_info['exam_capacity']} Seats", meta_style),
                Paragraph(f"<b>Invigilator:</b> {fac_names}  |  <b>TAs:</b> {ta_names}", meta_style),
            ],
            [
                Paragraph("  •  ".join(cohort_summaries), meta_style),
                "",
                "",
            ],
        ]
        hdr_tbl = Table(header_table_data, colWidths=[95 * mm, 65 * mm, 117 * mm])
        hdr_tbl.setStyle(
            TableStyle([
                ("SPAN", (0, 1), (2, 1)),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#334155")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#FFFFFF")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ])
        )
        story.append(hdr_tbl)
        story.append(Spacer(1, 4 * mm))

        n_rows = int(r_info["rows"])
        n_cols = int(r_info["columns"])
        seat_by_rc = {(int(r.row), int(r.column)): r for r in sub_sp.itertuples()}

        grid_data = [[Paragraph(f"<b>ROW-{c}</b>", cell_style) for c in range(1, n_cols + 1)]]
        cell_bgs = []

        for r_idx in range(1, n_rows + 1):
            row_cells = []
            for c_idx in range(1, n_cols + 1):
                occ = seat_by_rc.get((r_idx, c_idx))
                if occ is not None:
                    pwd_mark = " [PwD]" if int(occ.requires_ground_floor) == 1 else ""
                    txt = (
                        f"<b>{occ.department} • S{occ.semester}</b>{pwd_mark}<br/>"
                        f"<b>{occ.student_id}</b><br/>"
                        f"<font color='#334155'>{occ.exam_id} ({occ.seat_id})</font>"
                    )
                    row_cells.append(Paragraph(txt, cell_style))
                    bg = DEPT_PDF_COLORS.get(occ.department, colors.HexColor("#F8FAFC"))
                    cell_bgs.append(("BACKGROUND", (c_idx - 1, r_idx), (c_idx - 1, r_idx), bg))
                else:
                    row_cells.append(Paragraph("<font color='#94A3B8'>****<br/>VACANT</font>", cell_style))
                    cell_bgs.append(("BACKGROUND", (c_idx - 1, r_idx), (c_idx - 1, r_idx), colors.HexColor("#F8FAFC")))
            grid_data.append(row_cells)

        col_w = (277 * mm) / max(1, n_cols)
        seat_tbl = Table(grid_data, colWidths=[col_w] * n_cols, repeatRows=1)
        base_style = [
            ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#0F172A")),
            ("INNERGRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#94A3B8")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ] + cell_bgs
        seat_tbl.setStyle(TableStyle(base_style))
        story.append(seat_tbl)

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def build_duty_roster_pdf(
    data_dir: str,
    out_dir: str,
    slot_filter: str = "ALL",
    include_mnnit_logo: bool = True,
) -> bytes:
    d_path, o_path = Path(data_dir), Path(out_dir)
    roster_df = pd.read_csv(o_path / "duty_roster.csv")
    if slot_filter != "ALL":
        roster_df = roster_df[roster_df["slot_id"] == slot_filter]

    roster_df = roster_df.copy()
    roster_df["Duty Role"] = roster_df["role"].map(ROLE_CLEAN).fillna(roster_df["role"])
    roster_df["Floor Access"] = roster_df["requires_ground_floor"].map({1: "Ground Floor Only", 0: "Standard"})

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RosterTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        alignment=1,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "RosterSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        alignment=1,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )

    scope_label = "All Examination Sessions" if slot_filter == "ALL" else f"Session {slot_filter}"
    story = []
    logo_img = _get_mnnit_pdf_logo(14, 14) if include_mnnit_logo else None
    if logo_img is not None:
        story.append(logo_img)
        story.append(Spacer(1, 2 * mm))

    story.append(Paragraph(f"Faculty, Professor & Invigilator Duty Roster — {scope_label}", title_style))
    story.append(Paragraph("ExamSync Automated Resource Allocation • Regular, Sick-Room, Reserve & TA Assignments", sub_style))

    display_df = roster_df[[
        "date", "slot_id", "start_time", "end_time", "room_id",
        "person_id", "designation", "department", "Duty Role", "Floor Access"
    ]].sort_values(["slot_id", "room_id", "Duty Role", "person_id"])

    headers = [
        "Exam Date", "Slot", "Start", "End", "Room",
        "Person ID", "Designation", "Dept", "Assigned Duty Role", "Floor Access"
    ]
    table_data = [headers] + display_df.astype(str).values.tolist()

    col_widths = [24 * mm, 16 * mm, 18 * mm, 18 * mm, 22 * mm, 24 * mm, 44 * mm, 18 * mm, 52 * mm, 37 * mm]
    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 1), (-1, -1), 7.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(tbl)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def build_department_yearwise_schedule_pdf(
    data_dir: str,
    out_dir: str,
    dept_filter: str = "ALL",
    include_mnnit_logo: bool = True,
) -> bytes:
    d_path, o_path = Path(data_dir), Path(out_dir)
    tt_df = pd.read_csv(o_path / "daywise_course_timetable.csv")

    if dept_filter != "ALL":
        tt_df = tt_df[tt_df["department"] == dept_filter]

    tt_df = tt_df.copy()
    tt_df["semester_num"] = pd.to_numeric(tt_df["semester"], errors="coerce").fillna(1).astype(int)
    tt_df["academic_year"] = ((tt_df["semester_num"] + 1) // 2).map(
        lambda y: f"Year {y} (Semesters {2 * y - 1} & {2 * y})"
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    styles = getSampleStyleSheet()
    dept_banner_style = ParagraphStyle(
        "DeptBanner",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=18,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=2,
    )
    dept_meta_style = ParagraphStyle(
        "DeptMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8,
    )
    year_hdr_style = ParagraphStyle(
        "YearHeader",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=6,
        spaceAfter=4,
    )

    story = []
    departments = sorted(tt_df["department"].dropna().unique())

    for idx, dept in enumerate(departments):
        if idx > 0:
            story.append(PageBreak())

        d_sub = tt_df[tt_df["department"] == dept].sort_values(
            ["academic_year", "date", "start_time", "exam_id"]
        )
        date_min = d_sub["date"].min()
        date_max = d_sub["date"].max()
        total_courses = len(d_sub)
        total_stu = int(pd.to_numeric(d_sub["registered_students"], errors="coerce").fillna(0).sum())

        meta_para = Paragraph(
            f"<b>Total Courses:</b> {total_courses}  |  "
            f"<b>Total Enrollments:</b> {total_stu:,}<br/>"
            f"<b>Schedule Window:</b> {date_min} to {date_max}",
            dept_meta_style,
        )
        logo_img = _get_mnnit_pdf_logo(13, 13) if include_mnnit_logo else None
        if logo_img is not None:
            info_tbl = Table(
                [[
                    logo_img,
                    Paragraph(f"DEPARTMENT EXAMINATION SCHEDULE — {dept}", dept_banner_style),
                    meta_para,
                ]],
                colWidths=[16 * mm, 141 * mm, 116 * mm],
            )
        else:
            info_tbl = Table(
                [[
                    Paragraph(f"DEPARTMENT EXAMINATION SCHEDULE — {dept}", dept_banner_style),
                    meta_para,
                ]],
                colWidths=[155 * mm, 118 * mm],
            )

        info_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#0F172A")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ])
        )
        story.append(info_tbl)
        story.append(Spacer(1, 3 * mm))

        for yr_label, yr_grp in d_sub.groupby("academic_year", sort=True):
            yr_stu = int(pd.to_numeric(yr_grp["registered_students"], errors="coerce").fillna(0).sum())
            story.append(
                Paragraph(
                    f"{yr_label}  —  {len(yr_grp)} Courses ({yr_stu:,} Student Enrollments)",
                    year_hdr_style,
                )
            )

            rows_data = [
                ["Date", "Slot", "Time Window", "Sem", "Course Code", "Course Title", "Duration", "Students"]
            ]
            for r in yr_grp.itertuples():
                rows_data.append([
                    str(r.date),
                    str(r.slot_id),
                    f"{r.start_time} - {r.end_time}",
                    f"Sem {r.semester}",
                    str(r.exam_id),
                    str(r.subject_name),
                    f"{r.duration_minutes} min",
                    str(r.registered_students),
                ])

            col_widths = [26 * mm, 16 * mm, 34 * mm, 18 * mm, 28 * mm, 117 * mm, 20 * mm, 20 * mm]
            yr_tbl = Table(rows_data, colWidths=col_widths, repeatRows=1)
            yr_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 1), (-1, -1), 7.8),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("ALIGN", (1, 0), (1, -1), "CENTER"),
                    ("ALIGN", (3, 0), (3, -1), "CENTER"),
                    ("ALIGN", (6, 0), (7, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            story.append(yr_tbl)
            story.append(Spacer(1, 2.5 * mm))

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def build_clean_excel_workbook(data_dir: str, out_dir: str) -> bytes:
    d_path, o_path = Path(data_dir), Path(out_dir)

    timetable = pd.read_csv(o_path / "daywise_course_timetable.csv")
    seating = pd.read_csv(o_path / "seating_plan.csv")
    roster = pd.read_csv(o_path / "duty_roster.csv")
    report = json.loads((o_path / "validation_report.json").read_text())

    tt_clean = timetable[[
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
        "duration_minutes": "Duration (Minutes)",
        "registered_students": "Enrolled Students",
    })

    seat_clean = seating[[
        "slot_id", "room_id", "seat_id", "row", "column",
        "student_id", "department", "semester", "exam_id", "requires_ground_floor"
    ]].copy()
    seat_clean["requires_ground_floor"] = seat_clean["requires_ground_floor"].map({1: "Yes (Ground Floor)", 0: "No"})
    seat_clean = seat_clean.rename(columns={
        "slot_id": "Session Slot",
        "room_id": "Room Number",
        "seat_id": "Seat Position",
        "row": "Row Number",
        "column": "Column Number",
        "student_id": "Student ID",
        "department": "Department",
        "semester": "Semester",
        "exam_id": "Course Code",
        "requires_ground_floor": "PwD Ground Floor Required",
    })

    roster_clean = roster[[
        "date", "start_time", "end_time", "slot_id", "room_id",
        "person_id", "designation", "department", "role", "requires_ground_floor"
    ]].copy()
    roster_clean["role"] = roster_clean["role"].map(ROLE_CLEAN).fillna(roster_clean["role"])
    roster_clean["requires_ground_floor"] = roster_clean["requires_ground_floor"].map({1: "Yes (Ground Floor)", 0: "No"})
    roster_clean = roster_clean.rename(columns={
        "date": "Exam Date",
        "start_time": "Start Time",
        "end_time": "End Time",
        "slot_id": "Session Slot",
        "room_id": "Room Number",
        "person_id": "Personnel ID",
        "designation": "Academic Designation",
        "department": "Department",
        "role": "Assigned Duty Role",
        "requires_ground_floor": "PwD Ground Floor Required",
    })

    rooms_df = pd.read_csv(d_path / "rooms.csv")
    occ_summary = (
        seating.groupby(["slot_id", "room_id"])
        .agg(
            Seated_Students=("student_id", "count"),
            Departments_Present=("department", lambda x: ", ".join(sorted(x.unique()))),
            Department_Count=("department", "nunique"),
        )
        .reset_index()
        .merge(rooms_df[["room_id", "floor", "exam_capacity"]], on="room_id")
    )
    occ_summary["Utilization (%)"] = (100.0 * occ_summary["Seated_Students"] / occ_summary["exam_capacity"]).round(1)
    occ_clean = occ_summary[[
        "slot_id", "room_id", "floor", "Seated_Students", "exam_capacity",
        "Utilization (%)", "Department_Count", "Departments_Present"
    ]].rename(columns={
        "slot_id": "Session Slot",
        "room_id": "Room Number",
        "floor": "Floor Level",
        "Seated_Students": "Occupied Seats",
        "exam_capacity": "Total Room Capacity",
        "Department_Count": "Number of Departments",
        "Departments_Present": "Departments Seated",
    })

    audit_rows = [
        {"Audit Metric": "Validation Status", "Result": report["status"]},
        {"Audit Metric": "Constraint Violations Count", "Result": report["constraint_violations_count"]},
        {"Audit Metric": "Total Courses Scheduled", "Result": report["total_exams_scheduled"]},
        {"Audit Metric": "Total Student Registrations Seated", "Result": report["total_registrations_seated"]},
        {"Audit Metric": "Active Regular Room-Sessions", "Result": report["active_regular_room_sessions"]},
        {"Audit Metric": "Average Room Utilization (%)", "Result": report["average_room_utilization_pct"]},
        {"Audit Metric": "Minimum TA Duties Assigned", "Result": report["ta_min_duties"]},
        {"Audit Metric": "Maximum TA Duties Assigned", "Result": report["ta_max_duties"]},
        {"Audit Metric": "TA Duty Workload Spread", "Result": report["ta_workload_spread"]},
        {"Audit Metric": "PwD Ground-Floor Compliance (%)", "Result": report["pwd_compliance_pct"]},
    ]
    audit_clean = pd.DataFrame(audit_rows)

    sheets = {
        "Course Timetable": tt_clean,
        "Room Occupancy": occ_clean,
        "Student Seating Plan": seat_clean,
        "Faculty & TA Roster": roster_clean,
        "Validation Summary": audit_clean,
    }

    buf = io.BytesIO()
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10.5, color="0F172A")

    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False)
            ws = writer.sheets[sheet_name]
            ws.freeze_panes = "A2"

            for col_idx, col_name in enumerate(df.columns, start=1):
                cell = ws.cell(row=1, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="left", vertical="center")

                max_len = max(
                    len(str(col_name)),
                    df[col_name].astype(str).map(len).max() if len(df) > 0 else 0,
                )
                ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 5, 42)

            for row_cells in ws.iter_rows(min_row=2, max_row=ws.max_row):
                for c in row_cells:
                    c.font = body_font
                    c.alignment = Alignment(horizontal="left", vertical="center")

    buf.seek(0)
    return buf.getvalue()
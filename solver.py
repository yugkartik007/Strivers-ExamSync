import json
import math
from datetime import datetime, timedelta
from pathlib import Path
import networkx as nx
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

WEEKDAY_MAP = {
    "Monday": 0, "Tuesday": 1, "Wednesday": 2,
    "Thursday": 3, "Friday": 4, "Saturday": 5, "Sunday": 6,
}


def parse_allowed_weekdays(rule_str: str) -> set[int]:
    rule_str = str(rule_str).strip()
    if "-" in rule_str:
        s_str, e_str = [x.strip() for x in rule_str.split("-", 1)]
        s_idx, e_idx = WEEKDAY_MAP[s_str], WEEKDAY_MAP[e_str]
        return set(range(s_idx, e_idx + 1)) if s_idx <= e_idx else (set(range(s_idx, 7)) | set(range(0, e_idx + 1)))
    return {WEEKDAY_MAP[x.strip()] for x in rule_str.split(",") if x.strip() in WEEKDAY_MAP}


def rebuild_window_and_availability(data_dir: str):
    p = Path(data_dir)
    policy_df = pd.read_csv(p / "policy.csv")
    policy = dict(zip(policy_df["parameter"], policy_df["value"]))

    start_date = datetime.strptime(str(policy["exam_start_date"]), "%Y-%m-%d").date()
    cal_days = int(policy["exam_calendar_days"])
    allowed_wd = parse_allowed_weekdays(policy.get("allowed_weekdays", "Monday-Friday"))
    slots_per_day = int(policy.get("slots_per_day", 2))

    existing_days = {}
    if (p / "exam_days.csv").exists():
        ed = pd.read_csv(p / "exam_days.csv")
        existing_days = dict(zip(ed["date"].astype(str), ed["is_exam_day"].astype(int)))

    day_rows = []
    for offset in range(cal_days):
        d = start_date + timedelta(days=offset)
        ds = d.strftime("%Y-%m-%d")
        is_exam = existing_days[ds] if ds in existing_days else (1 if d.weekday() in allowed_wd else 0)
        day_rows.append({"date": ds, "is_exam_day": is_exam})
    exam_days_df = pd.DataFrame(day_rows)
    exam_days_df.to_csv(p / "exam_days.csv", index=False)

    slot_times = [("09:00", "12:00"), ("14:00", "17:00"), ("18:00", "21:00")][:slots_per_day]
    slot_rows, idx = [], 1
    for _, r in exam_days_df[exam_days_df["is_exam_day"] == 1].iterrows():
        for st, et in slot_times:
            slot_rows.append({"slot_id": f"T{idx:02d}", "date": r["date"], "start_time": st, "end_time": et})
            idx += 1
    slots_df = pd.DataFrame(slot_rows)
    slots_df.to_csv(p / "slots.csv", index=False)

    pers_df = pd.read_csv(p / "personnel.csv")
    unavail_df = pd.read_csv(p / "personnel_unavailability.csv") if (p / "personnel_unavailability.csv").exists() else pd.DataFrame(columns=["person_id", "start_date", "end_date", "scope"])

    pa_rows = []
    for pid in pers_df["person_id"]:
        p_un = unavail_df[unavail_df["person_id"] == pid]
        for _, s in slots_df.iterrows():
            avail = 1
            for _, u in p_un.iterrows():
                if str(u["start_date"]) <= str(s["date"]) <= str(u["end_date"]):
                    scope = str(u["scope"]).strip().lower()
                    if scope == "full_day" or (scope == "morning" and str(s["start_time"]) < "12:00") or (scope == "afternoon" and str(s["start_time"]) >= "12:00"):
                        avail = 0
            pa_rows.append({"person_id": pid, "slot_id": s["slot_id"], "available": avail})
    pd.DataFrame(pa_rows).to_csv(p / "personnel_availability.csv", index=False)

    rooms_df = pd.read_csv(p / "rooms.csv")
    old_ra = {}
    if (p / "room_availability.csv").exists():
        ra_df = pd.read_csv(p / "room_availability.csv")
        old_ra = dict(zip(zip(ra_df["room_id"], ra_df["slot_id"]), ra_df["available"]))
    ra_rows = [
        {"room_id": rid, "slot_id": sid, "available": int(old_ra.get((rid, sid), 1))}
        for rid in rooms_df["room_id"]
        for sid in slots_df["slot_id"]
    ]
    pd.DataFrame(ra_rows).to_csv(p / "room_availability.csv", index=False)


def load_dataset(data_dir: str) -> dict:
    p = Path(data_dir)
    policy_df = pd.read_csv(p / "policy.csv")
    return {
        "policy": dict(zip(policy_df["parameter"], policy_df["value"])),
        "slots": pd.read_csv(p / "slots.csv"),
        "rooms": pd.read_csv(p / "rooms.csv"),
        "room_avail": pd.read_csv(p / "room_availability.csv"),
        "seats": pd.read_csv(p / "seats.csv"),
        "students": pd.read_csv(p / "students.csv"),
        "subjects": pd.read_csv(p / "subjects.csv"),
        "regs": pd.read_csv(p / "registrations.csv"),
        "personnel": pd.read_csv(p / "personnel.csv"),
        "pers_avail": pd.read_csv(p / "personnel_availability.csv"),
    }


def run_preflight_checks(data: dict) -> list[str]:
    errors = []
    policy, slots, rooms, room_avail = data["policy"], data["slots"], data["rooms"], data["room_avail"]
    regs, pers, pers_avail = data["regs"], data["personnel"], data["pers_avail"]

    num_slots = len(slots)
    if num_slots == 0:
        return ["No active exam slots exist in the configured date window."]

    reg_rooms = rooms[rooms["room_type"] == "regular"]
    avail_lookup = dict(zip(zip(room_avail["room_id"], room_avail["slot_id"]), room_avail["available"]))

    total_cap = sum(
        int(r["exam_capacity"])
        for _, r in reg_rooms.iterrows()
        for t in slots["slot_id"]
        if avail_lookup.get((r["room_id"], t), 0) == 1
    )
    if len(regs) > total_cap:
        errors.append(f"Seat Shortage: {len(regs)} student exam registrations exceed {total_cap} total regular seat-slots.")

    stu_counts = regs.groupby("student_id")["exam_id"].count()
    if not stu_counts.empty and stu_counts.max() > num_slots:
        errors.append(f"Window Too Short: A student has {stu_counts.max()} exams, but only {num_slots} slots exist.")

    fac = pers[pers["designation"] != "Teaching Assistant"]
    total_reg_quota = int(fac["regular_quota"].fillna(0).sum())
    total_res_quota = int(fac["reserve_quota"].fillna(0).sum())
    min_res = int(policy["min_reserve_faculty_per_active_slot"])
    if total_res_quota < num_slots * min_res:
        errors.append(f"Reserve Faculty Shortage: Total reserve quota ({total_res_quota}) < required ({num_slots * min_res}) across {num_slots} slots.")

    avail_counts = pers_avail.groupby("person_id")["available"].sum().to_dict()
    for _, row in fac.iterrows():
        req = int(row["regular_quota"] or 0) + int(row["reserve_quota"] or 0)
        av = int(avail_counts.get(row["person_id"], 0))
        if av < req:
            errors.append(f"Faculty {row['person_id']} ({row['designation']}) requires {req} duties but is only available for {av} slots.")

    max_room_sessions = sum(
        1 for _, r in reg_rooms.iterrows() for t in slots["slot_id"] if avail_lookup.get((r["room_id"], t), 0) == 1
    )
    sick_per_slot = int(policy["faculty_per_sick_room"]) if int(policy["sick_room_duty_counts_as_regular"]) == 1 else 0
    if total_reg_quota > max_room_sessions + num_slots * sick_per_slot:
        errors.append(
            f"Room-Session Deficit: Faculty regular quotas require {total_reg_quota} duties, "
            f"exceeding max available room-sessions + sick duties ({max_room_sessions + num_slots * sick_per_slot})."
        )
    return errors


def verify_solution(data: dict, sched_df: pd.DataFrame, seating_df: pd.DataFrame, roster_df: pd.DataFrame) -> dict:
    policy, rooms, pers, regs = data["policy"], data["rooms"], data["personnel"], data["regs"]
    violations = []

    if len(seating_df) != len(regs):
        violations.append(f"Seated count ({len(seating_df)}) != registrations ({len(regs)}).")
    if seating_df.duplicated(subset=["slot_id", "student_id"]).sum() > 0:
        violations.append("Simultaneous student exam clash detected.")

    room_depts = seating_df.groupby(["slot_id", "room_id"])["department"].nunique()
    if (room_depts < int(policy["min_departments_per_regular_room"])).any():
        violations.append("Active regular room found with fewer than 2 departments.")

    coord_dept = {(r.slot_id, r.room_id, int(r.row), int(r.column)): r.department for r in seating_df.itertuples()}
    adj_conflicts = sum(
        1 for (sl, rm, r, c), d in coord_dept.items()
        if coord_dept.get((sl, rm, r + 1, c)) == d or coord_dept.get((sl, rm, r, c + 1)) == d
    )
    if adj_conflicts > 0:
        violations.append(f"{adj_conflicts} adjacent same-department seat pairs found.")

    gf_num = int(policy["ground_floor_number"])
    room_floor = dict(zip(rooms["room_id"], rooms["floor"]))
    pwd_stu_bad = (seating_df["requires_ground_floor"] == 1) & (seating_df["room_id"].map(room_floor) != gf_num)
    pwd_pers_bad = (roster_df["requires_ground_floor"] == 1) & (roster_df["room_id"].map(room_floor) != gf_num)
    if pwd_stu_bad.any() or pwd_pers_bad.any():
        violations.append("Ground-floor accessibility violation detected.")

    fac = pers[pers["designation"] != "Teaching Assistant"]
    reg_roles = ["Faculty_Regular", "Faculty_Sick_Room"] if int(policy["sick_room_duty_counts_as_regular"]) == 1 else ["Faculty_Regular"]
    reg_counts = roster_df[roster_df["role"].isin(reg_roles)].groupby("person_id").size().to_dict()
    res_counts = roster_df[roster_df["role"] == "Faculty_Reserve"].groupby("person_id").size().to_dict()
    for _, row in fac.iterrows():
        pid = row["person_id"]
        if reg_counts.get(pid, 0) != int(row["regular_quota"] or 0) or res_counts.get(pid, 0) != int(row["reserve_quota"] or 0):
            violations.append(f"Faculty {pid} quota mismatch.")

    ta_ids = list(pers[pers["designation"] == "Teaching Assistant"]["person_id"])
    ta_counts = roster_df[roster_df["role"] == "TA"].groupby("person_id").size().reindex(ta_ids, fill_value=0)
    ta_spread = int(ta_counts.max() - ta_counts.min()) if len(ta_counts) > 0 else 0
    if ta_spread > int(policy["ta_max_workload_difference"]):
        violations.append(f"TA spread ({ta_spread}) exceeds limit.")

    room_cap = dict(zip(rooms["room_id"], rooms["exam_capacity"]))
    active_pairs = seating_df[["slot_id", "room_id"]].drop_duplicates()
    total_active_cap = sum(int(room_cap[r]) for r in active_pairs["room_id"])
    util_pct = round(100.0 * len(seating_df) / max(1, total_active_cap), 1)

    return {
        "status": "VALID" if len(violations) == 0 else "INVALID",
        "constraint_violations_count": len(violations),
        "violations": violations,
        "total_exams_scheduled": int(len(sched_df)),
        "total_registrations_seated": int(len(seating_df)),
        "active_regular_room_sessions": int(len(active_pairs)),
        "average_room_utilization_pct": util_pct,
        "ta_min_duties": int(ta_counts.min()) if len(ta_counts) else 0,
        "ta_max_duties": int(ta_counts.max()) if len(ta_counts) else 0,
        "ta_workload_spread": ta_spread,
        "pwd_compliance_pct": 100.0 if not (pwd_stu_bad.any() or pwd_pers_bad.any()) else 0.0,
    }


def solve_examsync(data_dir: str, output_dir: str) -> dict:
    data = load_dataset(data_dir)
    preflight_errors = run_preflight_checks(data)
    if preflight_errors:
        return {"status": "INFEASIBLE", "stage": "Pre-Flight Check", "errors": preflight_errors}

    policy, slots, rooms, room_avail = data["policy"], data["slots"], data["rooms"], data["room_avail"]
    seats_df, students, subjects, regs = data["seats"], data["students"], data["subjects"], data["regs"]
    pers, pers_avail = data["personnel"], data["pers_avail"]

    slot_ids = list(slots["slot_id"])
    slot_dates = dict(zip(slots["slot_id"], slots["date"]))
    num_slots = len(slot_ids)
    exam_ids = list(subjects["exam_id"])

    course_students = regs.groupby("exam_id")["student_id"].apply(set).to_dict()
    stu_dept = dict(zip(students["student_id"], students["department"]))
    stu_sem = dict(zip(students["student_id"], students["semester"]))
    stu_pwd = dict(zip(students["student_id"], students["requires_ground_floor"]))

    gf_num = int(policy["ground_floor_number"])
    reg_rooms = rooms[rooms["room_type"] == "regular"].copy()
    reg_room_ids = list(reg_rooms["room_id"])
    room_floor = dict(zip(reg_rooms["room_id"], reg_rooms["floor"]))
    room_cap = dict(zip(reg_rooms["room_id"], reg_rooms["exam_capacity"]))
    avail_lookup = dict(zip(zip(room_avail["room_id"], room_avail["slot_id"]), room_avail["available"]))

    # STAGE 1: WELSH-POWELL CONFLICT GRAPH COLORING
    G = nx.Graph()
    for e in exam_ids:
        stus = course_students.get(e, set())
        G.add_node(e, size=len(stus), pwd=sum(stu_pwd[s] for s in stus))
    for i in range(len(exam_ids)):
        for j in range(i + 1, len(exam_ids)):
            if course_students.get(exam_ids[i], set()) & course_students.get(exam_ids[j], set()):
                G.add_edge(exam_ids[i], exam_ids[j])

    ordered_exams = sorted(exam_ids, key=lambda e: (-G.degree(e), -G.nodes[e]["size"]))
    slot_max_cap, slot_gf_cap = {}, {}
    for t in slot_ids:
        av_r = reg_rooms[reg_rooms["room_id"].map(lambda r: avail_lookup.get((r, t), 0) == 1)]
        slot_max_cap[t] = int(av_r["exam_capacity"].sum() * 0.90)
        slot_gf_cap[t] = int(av_r[av_r["floor"] == gf_num]["exam_capacity"].sum() * 0.85)

    exam_slot = {}
    slot_used_cap = {t: 0 for t in slot_ids}
    slot_used_pwd = {t: 0 for t in slot_ids}

    for e in ordered_exams:
        neighbor_slots = [exam_slot[nb] for nb in G.neighbors(e) if nb in exam_slot]
        neighbor_dates = [slot_dates[st] for st in neighbor_slots]
        best_t, best_score = None, (10**9, 10**9, 10**9)
        for t_idx, t in enumerate(slot_ids):
            if t in neighbor_slots:
                continue
            if slot_used_cap[t] + G.nodes[e]["size"] > slot_max_cap[t]:
                continue
            if slot_used_pwd[t] + G.nodes[e]["pwd"] > slot_gf_cap[t]:
                continue
            same_day = sum(1 for d in neighbor_dates if d == slot_dates[t])
            min_dist = min([abs(t_idx - slot_ids.index(ns)) for ns in neighbor_slots] or [num_slots])
            score = (same_day, -min_dist, slot_used_cap[t])
            if score < best_score:
                best_score, best_t = score, t
        if best_t is None:
            return {"status": "INFEASIBLE", "stage": "Stage 1: Graph Coloring Timetabling", "errors": [f"Could not place course {e} without student or room-capacity conflict."]}
        exam_slot[e] = best_t
        slot_used_cap[best_t] += G.nodes[e]["size"]
        slot_used_pwd[best_t] += G.nodes[e]["pwd"]

    slot_exams = {t: [e for e, st in exam_slot.items() if st == t] for t in slot_ids}
    active_slots = [t for t in slot_ids if len(slot_exams[t]) > 0]

    # STAGE 2: CHECKERBOARD 2-COLORING PARITY (SCIPY MILP)
    room_seats = {}
    for r_id, grp in seats_df.groupby("room_id"):
        gs = grp.sort_values(["row", "column"])
        room_seats[r_id] = {
            "even": list(gs[(gs["row"] + gs["column"]) % 2 == 0]["seat_id"]),
            "odd": list(gs[(gs["row"] + gs["column"]) % 2 == 1]["seat_id"]),
        }

    depts = sorted(students["department"].unique())
    slot_dept_tot = {t: {d: 0 for d in depts} for t in active_slots}
    slot_dept_pwd = {t: {d: 0 for d in depts} for t in active_slots}
    for t in active_slots:
        for e in slot_exams[t]:
            for s in course_students[e]:
                d = stu_dept[s]
                slot_dept_tot[t][d] += 1
                if stu_pwd[s] == 1:
                    slot_dept_pwd[t][d] += 1

    gf_rooms = [r for r in reg_room_ids if room_floor[r] == gf_num]

    def solve_slot_rooms(t: str, exact_k: int | None = None, minimize: bool = True):
        var_idx, lb, ub, integ, c_obj = {}, [], [], [], []
        def add_v(name, l, u, cost=0.0):
            idx = len(lb)
            var_idx[name] = idx
            lb.append(l); ub.append(u); integ.append(1); c_obj.append(cost)
            return idx

        for r in reg_room_ids:
            is_av = 1 if avail_lookup.get((r, t), 0) == 1 else 0
            add_v(("act", r), 0, is_av, 1.0 if minimize else -1.0)
            me, mo = len(room_seats[r]["even"]), len(room_seats[r]["odd"])
            for d in depts:
                has_d = 1 if (is_av and slot_dept_tot[t][d] > 0) else 0
                add_v(("de", r, d), 0, has_d, 0.0)
                add_v(("do", r, d), 0, has_d, 0.0)
                add_v(("ec", r, d), 0, min(me, slot_dept_tot[t][d]) if has_d else 0, 0.0)
                add_v(("oc", r, d), 0, min(mo, slot_dept_tot[t][d]) if has_d else 0, 0.0)

        rows_A, lhs, rhs = [], [], []
        def add_c(coeffs, l, u):
            rows_A.append(coeffs); lhs.append(l); rhs.append(u)

        for r in reg_room_ids:
            a = var_idx[("act", r)]
            me, mo = len(room_seats[r]["even"]), len(room_seats[r]["odd"])
            for d in depts:
                de, do = var_idx[("de", r, d)], var_idx[("do", r, d)]
                ec, oc = var_idx[("ec", r, d)], var_idx[("oc", r, d)]
                add_c({de: 1, do: 1, a: -1}, -np.inf, 0)
                add_c({ec: 1, de: -me}, -np.inf, 0)
                add_c({ec: 1, de: -1}, 0, np.inf)
                add_c({oc: 1, do: -mo}, -np.inf, 0)
                add_c({oc: 1, do: -1}, 0, np.inf)
            add_c({var_idx[("ec", r, d)]: 1 for d in depts}, -np.inf, me)
            add_c({var_idx[("oc", r, d)]: 1 for d in depts}, -np.inf, mo)
            c1 = {var_idx[("de", r, d)]: 1 for d in depts}; c1[a] = -1; add_c(c1, 0, np.inf)
            c2 = {var_idx[("do", r, d)]: 1 for d in depts}; c2[a] = -1; add_c(c2, 0, np.inf)

        for d in depts:
            c_tot = {}
            for r in reg_room_ids:
                c_tot[var_idx[("ec", r, d)]] = 1; c_tot[var_idx[("oc", r, d)]] = 1
            add_c(c_tot, slot_dept_tot[t][d], slot_dept_tot[t][d])
            if slot_dept_pwd[t][d] > 0:
                c_gf = {}
                for r in gf_rooms:
                    c_gf[var_idx[("ec", r, d)]] = 1; c_gf[var_idx[("oc", r, d)]] = 1
                add_c(c_gf, slot_dept_pwd[t][d], np.inf)

        if exact_k is not None:
            add_c({var_idx[("act", r)]: 1 for r in reg_room_ids}, exact_k, exact_k)

        A = lil_matrix((len(rows_A), len(lb)), dtype=float)
        for ri, cf in enumerate(rows_A):
            for ci, v in cf.items():
                A[ri, ci] = v
        res = milp(c=np.array(c_obj), integrality=np.array(integ), bounds=Bounds(lb, ub), constraints=LinearConstraint(A.tocsc(), lhs, rhs))
        return res, var_idx

    fac = pers[pers["designation"] != "Teaching Assistant"]
    total_reg_quota = int(fac["regular_quota"].fillna(0).sum())
    sick_reg_used = len(active_slots) * (int(policy["faculty_per_sick_room"]) if int(policy["sick_room_duty_counts_as_regular"]) == 1 else 0)
    target_room_sessions = total_reg_quota - sick_reg_used

    min_sols, max_sols = {}, {}
    for t in active_slots:
        r_min, vi_min = solve_slot_rooms(t, minimize=True)
        r_max, vi_max = solve_slot_rooms(t, minimize=False)
        if not r_min.success or not r_max.success:
            return {"status": "INFEASIBLE", "stage": "Stage 2: Checkerboard Seating", "errors": [f"Cannot pack students with checkerboard department separation in slot {t}."]}
        min_sols[t] = (int(round(r_min.fun)), r_min, vi_min)
        max_sols[t] = (int(round(-r_max.fun)), r_max, vi_max)

    min_tot = sum(v[0] for v in min_sols.values())
    max_tot = sum(v[0] for v in max_sols.values())
    if not (min_tot <= target_room_sessions <= max_tot):
        return {"status": "INFEASIBLE", "stage": "Stage 2: Checkerboard Seating", "errors": [f"Faculty quotas require {target_room_sessions} active regular rooms, but valid seating supports {min_tot}–{max_tot} rooms."]}

    chosen_k = {t: min_sols[t][0] for t in active_slots}
    rem = target_room_sessions - min_tot
    for t in active_slots:
        if rem <= 0:
            break
        add_k = min(rem, max_sols[t][0] - chosen_k[t])
        chosen_k[t] += add_k
        rem -= add_k

    slot_room_sols = {}
    for t in active_slots:
        if chosen_k[t] == min_sols[t][0]:
            slot_room_sols[t] = (min_sols[t][1], min_sols[t][2])
        elif chosen_k[t] == max_sols[t][0]:
            slot_room_sols[t] = (max_sols[t][1], max_sols[t][2])
        else:
            r_ex, vi_ex = solve_slot_rooms(t, exact_k=chosen_k[t], minimize=True)
            if not r_ex.success:
                return {"status": "INFEASIBLE", "stage": "Stage 2: Checkerboard Seating", "errors": [f"Could not activate exact {chosen_k[t]} rooms in slot {t}."]}
            slot_room_sols[t] = (r_ex, vi_ex)

    seating_rows = []
    active_rooms_by_slot = {}
    for t in active_slots:
        res_t, vi_t = slot_room_sols[t]
        active_rooms_by_slot[t] = [r for r in reg_room_ids if round(res_t.x[vi_t[("act", r)]]) == 1]

        dept_queues = {d: [] for d in depts}
        for e in slot_exams[t]:
            for s in course_students[e]:
                dept_queues[stu_dept[s]].append((s, e))
        for d in depts:
            dept_queues[d].sort(key=lambda item: (-stu_pwd[item[0]], item[0]))

        ordered_rooms = [r for r in reg_room_ids if room_floor[r] == gf_num] + [r for r in reg_room_ids if room_floor[r] != gf_num]
        for r in ordered_rooms:
            if r not in active_rooms_by_slot[t]:
                continue
            even_pool, odd_pool = list(room_seats[r]["even"]), list(room_seats[r]["odd"])
            e_idx, o_idx = 0, 0
            for d in depts:
                n_e = int(round(res_t.x[vi_t[("ec", r, d)]]))
                n_o = int(round(res_t.x[vi_t[("oc", r, d)]]))
                for _ in range(n_e):
                    sid, eid = dept_queues[d].pop(0)
                    seating_rows.append({"slot_id": t, "room_id": r, "seat_id": even_pool[e_idx], "student_id": sid, "exam_id": eid, "department": d, "semester": stu_sem[sid], "requires_ground_floor": stu_pwd[sid]})
                    e_idx += 1
                for _ in range(n_o):
                    sid, eid = dept_queues[d].pop(0)
                    seating_rows.append({"slot_id": t, "room_id": r, "seat_id": odd_pool[o_idx], "student_id": sid, "exam_id": eid, "department": d, "semester": stu_sem[sid], "requires_ground_floor": stu_pwd[sid]})
                    o_idx += 1

    # STAGE 3: QUOTA-EXACT FACULTY & TA ASSIGNMENT (SCIPY MILP)
    pers_avail_lookup = dict(zip(zip(pers_avail["person_id"], pers_avail["slot_id"]), pers_avail["available"]))
    ta_df = pers[pers["designation"] == "Teaching Assistant"]
    fac_ids, ta_ids = list(fac["person_id"]), list(ta_df["person_id"])
    fac_reg_q = dict(zip(fac["person_id"], fac["regular_quota"].astype(int)))
    fac_res_q = dict(zip(fac["person_id"], fac["reserve_quota"].astype(int)))
    pers_gf = dict(zip(pers["person_id"], pers["requires_ground_floor"].astype(int)))

    v3, lb3, ub3, int3, c3 = {}, [], [], [], []
    def add_v3(name, l, u, cost=0.0):
        idx = len(lb3)
        v3[name] = idx
        lb3.append(l); ub3.append(u); int3.append(1); c3.append(cost)
        return idx

    for f in fac_ids:
        for t in active_slots:
            av = 1 if pers_avail_lookup.get((f, t), 0) == 1 else 0
            add_v3(("fs", f, t), 0, av)
            add_v3(("fr", f, t), 0, av if fac_res_q[f] > 0 else 0)
            for r in active_rooms_by_slot[t]:
                ok = 1 if (av == 1 and not (pers_gf[f] == 1 and room_floor[r] != gf_num)) else 0
                add_v3(("fg", f, r, t), 0, ok)

    for ta in ta_ids:
        for t in active_slots:
            av = 1 if pers_avail_lookup.get((ta, t), 0) == 1 else 0
            for r in active_rooms_by_slot[t]:
                ok = 1 if (av == 1 and not (pers_gf[ta] == 1 and room_floor[r] != gf_num)) else 0
                add_v3(("ta", ta, r, t), 0, ok)

    min_ta_idx = add_v3("min_ta", 0, num_slots, -0.01)
    max_ta_idx = add_v3("max_ta", 0, num_slots, 0.01)

    rows3, lhs3, rhs3 = [], [], []
    def add_c3(cf, l, u):
        rows3.append(cf); lhs3.append(l); rhs3.append(u)

    for f in fac_ids:
        for t in active_slots:
            cf = {v3[("fs", f, t)]: 1, v3[("fr", f, t)]: 1}
            for r in active_rooms_by_slot[t]:
                cf[v3[("fg", f, r, t)]] = 1
            add_c3(cf, -np.inf, 1)

    for ta in ta_ids:
        for t in active_slots:
            cf = {v3[("ta", ta, r, t)]: 1 for r in active_rooms_by_slot[t]}
            if cf:
                add_c3(cf, -np.inf, 1)

    ta_ratio = int(policy["ta_students_per_assistant"])
    for t in active_slots:
        for r in active_rooms_by_slot[t]:
            add_c3({v3[("fg", f, r, t)]: 1 for f in fac_ids}, 1, 1)
            req_ta = math.ceil(room_cap[r] / ta_ratio)
            add_c3({v3[("ta", ta, r, t)]: 1 for ta in ta_ids}, req_ta, req_ta)
        add_c3({v3[("fs", f, t)]: 1 for f in fac_ids}, 1, 1)
        add_c3({v3[("fr", f, t)]: 1 for f in fac_ids}, int(policy["min_reserve_faculty_per_active_slot"]), int(policy["max_reserve_faculty_per_active_slot"]))

    for f in fac_ids:
        cf_reg = {v3[("fs", f, t)]: 1 for t in active_slots}
        for t in active_slots:
            for r in active_rooms_by_slot[t]:
                cf_reg[v3[("fg", f, r, t)]] = 1
        add_c3(cf_reg, fac_reg_q[f], fac_reg_q[f])
        add_c3({v3[("fr", f, t)]: 1 for t in active_slots}, fac_res_q[f], fac_res_q[f])

    for ta in ta_ids:
        cf_ta = {v3[("ta", ta, r, t)]: 1 for t in active_slots for r in active_rooms_by_slot[t]}
        cf_min = dict(cf_ta); cf_min[min_ta_idx] = -1
        add_c3(cf_min, 0, np.inf)
        cf_max = dict(cf_ta); cf_max[max_ta_idx] = -1
        add_c3(cf_max, -np.inf, 0)

    add_c3({max_ta_idx: 1, min_ta_idx: -1}, -np.inf, int(policy["ta_max_workload_difference"]))

    A3 = lil_matrix((len(rows3), len(lb3)), dtype=float)
    for ri, cf in enumerate(rows3):
        for ci, v in cf.items():
            A3[ri, ci] = v

    res3 = milp(c=np.array(c3), integrality=np.array(int3), bounds=Bounds(lb3, ub3), constraints=LinearConstraint(A3.tocsc(), lhs3, rhs3))
    if not res3.success:
        return {"status": "INFEASIBLE", "stage": "Stage 3: Faculty & TA Rostering", "errors": ["Cannot assign faculty/TAs under availability, ground-floor, and exact quota constraints."]}

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    sched_df = subjects.copy()
    sched_df["slot_id"] = sched_df["exam_id"].map(exam_slot)
    sched_df = sched_df.merge(slots, on="slot_id")
    sched_df["registered_students"] = sched_df["exam_id"].map(lambda e: len(course_students.get(e, set())))
    sched_df.to_csv(out / "exam_schedule.csv", index=False)

    daywise_df = sched_df.sort_values(["date", "start_time", "department", "semester", "exam_id"])
    daywise_df.to_csv(out / "daywise_course_timetable.csv", index=False)

    seating_df = pd.DataFrame(seating_rows).merge(seats_df[["room_id", "seat_id", "row", "column"]], on=["room_id", "seat_id"])
    seating_df.to_csv(out / "seating_plan.csv", index=False)

    roster_rows = []
    for t in active_slots:
        for r in active_rooms_by_slot[t]:
            for f in fac_ids:
                if round(res3.x[v3[("fg", f, r, t)]]) == 1:
                    roster_rows.append({"slot_id": t, "room_id": r, "person_id": f, "role": "Faculty_Regular"})
            for ta in ta_ids:
                if round(res3.x[v3[("ta", ta, r, t)]]) == 1:
                    roster_rows.append({"slot_id": t, "room_id": r, "person_id": ta, "role": "TA"})
        for f in fac_ids:
            if round(res3.x[v3[("fs", f, t)]]) == 1:
                roster_rows.append({"slot_id": t, "room_id": "SICK", "person_id": f, "role": "Faculty_Sick_Room"})
            if round(res3.x[v3[("fr", f, t)]]) == 1:
                roster_rows.append({"slot_id": t, "room_id": "SICK", "person_id": f, "role": "Faculty_Reserve"})

    roster_df = pd.DataFrame(roster_rows).merge(pers[["person_id", "designation", "department", "requires_ground_floor"]], on="person_id").merge(slots[["slot_id", "date", "start_time", "end_time"]], on="slot_id")
    roster_df.to_csv(out / "duty_roster.csv", index=False)

    report = verify_solution(data, sched_df, seating_df, roster_df)
    (out / "validation_report.json").write_text(json.dumps(report, indent=2))
    return {"status": "SUCCESS", "report": report}

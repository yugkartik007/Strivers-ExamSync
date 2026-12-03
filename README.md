# ExamSync — Policy-Driven University Exam Scheduling

ExamSync is an interactive, Streamlit-based decision-support application for generating and inspecting university examination schedules. It is designed to coordinate exam time slots, classroom seating, faculty duties, Teaching Assistant (TA) allocation, accessibility requirements, and schedule changes caused by unavailable rooms or staff.

The project combines graph coloring, checkerboard seat assignment, constraint programming, pre-solve resource checks, and post-solve validation. Instead of relying on a manually maintained spreadsheet, an examination coordinator can configure scheduling policies, work with university datasets, inspect the resulting schedule, simulate disruptions, and export the results to an Excel workbook.

> **Project context:** The example scenario described in the project materials contains 600 students, 8 departments, 161 exams, 3,016 student–exam registrations, 10 working days, and 20 exam sessions. Results and runtime depend on the supplied data, policy settings, and machine used.

## Key capabilities

- **Timetable generation:** Creates a day-wise and session-wise timetable while preventing student exam clashes and considering preparation gaps between exams.
- **Classroom seat planning:** Displays room layouts as row-and-column seat grids and uses checkerboard parity to prevent horizontally or vertically adjacent students from the same department.
- **Faculty and TA allocation:** Assigns regular and reserve faculty duties, accounts for the dedicated `SICK` room, and balances TA workloads.
- **Accessibility-aware scheduling:** Restricts students and personnel marked as requiring ground-floor access to eligible Floor 0 rooms.
- **Policy editor:** Allows coordinators to adjust scheduling parameters, such as the exam window, holidays, TA-to-seat ratio, and available rooms, without editing solver code.
- **Disruption simulation:** Allows a room or faculty member to be marked unavailable so the schedule can be checked or repaired against the changed resources.
- **Validation and export:** Runs an independent audit of hard constraints and exports the schedule and related tables to a multi-sheet `.xlsx` workbook.

## Example problem scale and constraints

The following figures describe the example dataset and scenario in the project pitch material. They are not fixed limits of the scheduling approach.

| Item | Example value / rule |
|---|---:|
| Students | 600 |
| Departments | 8 |
| Exams | 161 |
| Student–exam registrations | 3,016 |
| Scheduling window | 10 working days / 20 sessions |
| Faculty | 40 |
| Teaching Assistants | 23 |
| Students requiring ground-floor rooms | 35 |
| Faculty requiring ground-floor rooms | 2 |
| TAs requiring ground-floor rooms | 3 |

### Scheduling rules represented in the example

1. **No student clashes:** A student cannot be assigned two exams in the same session. The timetable also aims to provide preparation gaps between exams.
2. **Department separation in seating:** Every active classroom must contain at least two departments. No two students seated directly beside one another horizontally or vertically may belong to the same department, including students from different semesters.
3. **Faculty duty quotas:** The example uses these designation quotas:

   | Designation | Regular duties | Reserve duties |
   |---|---:|---:|
   | Professor | 1 | 0 |
   | Associate Professor | 3 | 1 |
   | Assistant Professor | 4 | 2 |

4. **Dedicated `SICK` room:** One regular faculty member staffs the dedicated `SICK` room in every active session.
5. **Regular room-session target:** The example faculty supply totals 108 regular duties. The `SICK` room consumes 20 regular duties across 20 sessions, leaving an exact target of **108 − 20 = 88 regular classroom sessions** over the scheduling window.
6. **TA staffing and fairness:** Each active regular room receives `ceil(room_capacity / 20)` TAs in the example policy. TA workload spread is constrained so that the maximum and minimum duty counts differ by no more than one.
7. **Ground-floor access:** Any student or staff member marked `requires_ground_floor = 1` must be assigned to a room on the configured ground floor (Floor 0 in the example).

### Why the seating rule matters

The example dataset includes 32 CSE Semester 1 students and a 60-seat room named `R103`. Although 32 is less than the room's total capacity, the checkerboard rule permits at most 30 students from one department in that room under the example layout. Therefore, those 32 students must be split across at least two rooms.

## How ExamSync works

The scheduling workflow is divided into three stages so that timetable conflicts, seat coordinates, and staff assignments can be handled with focused models.

```mermaid
flowchart TD
    A[Upload university CSV data] --> B[Load policy settings]
    B --> C[Pre-flight resource and shortage analysis]
    C --> D[Stage 1: Exam timetable]
    D --> E[Stage 2: Room allocation and checkerboard seating]
    E --> F[Stage 3: Faculty and TA duty roster]
    F --> G[Independent post-solve audit]
    G --> H[Interactive views and Excel export]
    I[Room or staff disruption] --> C
```

### Stage 1 — Exam timetable

- Represents exams as nodes in a conflict graph.
- Connects two exams when they share at least one student.
- Uses NetworkX graph-coloring logic, described in the project as Welsh–Powell ordering, to schedule highly conflicted exams first into available sessions.
- Considers preparation gaps as part of timetable quality.

### Stage 2 — Room allocation and checkerboard seating

- Uses room capacities and accessibility requirements when placing students into rooms.
- Assigns seats by checkerboard parity, calculated from `(row + column) % 2`.
- Keeps departments in disjoint parity groups within each room so that a horizontal or vertical move always changes parity.
- Uses Google OR-Tools CP-SAT for room and seat-related constraints described in the project design.

### Stage 3 — Faculty and TA duty roster

- Assigns regular and reserve faculty duties according to designation quotas.
- Accounts for the regular faculty member required in the `SICK` room for every active session.
- Assigns TAs according to room capacity and the configured TA ratio.
- Enforces the TA workload-spread constraint in the example policy.

### Pre-flight analysis and independent audit

A pre-flight analyzer checks whether available seats, rooms, time slots, and staff can meet the requested schedule before solving. The post-solve auditor independently checks the generated timetable, seat assignments, accessibility restrictions, staff duties, and other hard constraints. If resources are insufficient, the application is intended to report the shortfall rather than present an invalid timetable as valid.

## Technology stack

| Technology | Role in ExamSync |
|---|---|
| Python | Main application and scheduling implementation |
| Streamlit | Coordinator-facing web application and editable tables |
| NetworkX | Exam conflict graph and Welsh–Powell graph-coloring workflow |
| Google OR-Tools (CP-SAT) | Constraint-based room, faculty, and TA allocation |
| Pandas | Dataset handling, pre-flight analysis, and validation tables |
| OpenPyXL | Multi-sheet Excel workbook generation |
| HTML/CSS | Presentation of interactive classroom seat grids within the app |

## Application areas

The interface described in the project contains five main areas:

1. **Day-Wise & Session-Wise Timetable** — filter the generated timetable by department, semester, and date.
2. **Interactive Checkerboard Seat Grid** — inspect each room's row-and-column seating layout, department coloring, and ground-floor accessibility indicators.
3. **Faculty & TA Duty Roster** — review regular, reserve, and `SICK` room duties, alongside TA workload distribution.
4. **No-Code Policy Editor & Live Disruption Simulator** — adjust policy settings and test changes such as an unavailable professor or classroom.
5. **Independent Validation Audit & Excel Export** — review hard-constraint checks and download the generated multi-sheet workbook.

## Installation

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd <YOUR_REPOSITORY_FOLDER>
```

Replace the placeholders with your GitHub repository URL and folder name.

### 2. Create and activate a virtual environment

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Run the Streamlit application

If the main Streamlit entry point is named `app.py`, run:

```bash
streamlit run app.py
```

If your entry-point script has another filename, replace `app.py` with that filename. The project notes describe the application as a Streamlit app but do not specify the final script filename.

## Input data and policy configuration

ExamSync is designed to work with uploaded university datasets and a policy configuration file named `policy.csv`. The policy settings described in the project include items such as the exam start date, calendar window, working weekdays, sessions per day, TA-to-seat ratio, reserve range, and ground-floor number.

**Important:** The project notes do not include the complete CSV schemas or exact required column names. Use the CSV files and headers expected by the implementation in your repository. Before publishing the project, add a small synthetic/sample dataset or a data dictionary that documents the required columns and valid values. Do not publish real student or staff personal information in a public repository.

## Example coordinator workflow

1. Upload the university exam, student, room, faculty, TA, and policy data required by the implementation.
2. Review the resource/shortage analysis and correct any missing or insufficient resources.
3. Configure the exam window, holidays, room availability, TA ratio, and accessibility floor setting.
4. Generate the timetable, room seating plan, and duty roster.
5. Inspect all five application areas, paying particular attention to clashes, adjacent seat assignments, accessibility, quotas, and TA workload.
6. Run the independent validation audit.
7. Export the resulting tables to the multi-sheet Excel workbook.
8. Simulate a room or faculty disruption and review whether the revised problem remains feasible.

## Design decisions

- **Why not use an LLM to generate the timetable?** The project uses deterministic graph and constraint-solving methods because a valid timetable must satisfy exact student, seat, accessibility, and staffing constraints. A language model's generated text is not a substitute for a constraint-feasibility check.
- **Why not use brute-force nested loops?** The combination of exams, sessions, room seats, and staff quotas creates many interacting constraints. Graph coloring and CP-SAT provide more structured approaches to conflict ordering and constraint search.
- **Why split the solver into stages?** Timetable generation, two-dimensional seating, and staff rostering have different structures. The staged design keeps these concerns separate while allowing validation across the final result.
- **Why make policies configurable?** Dates, holidays, rooms, TA ratios, and accessibility settings can vary across institutions. Keeping these values in policy data makes the workflow easier to adapt than hardcoding them in the solver.
- **Why Streamlit?** It provides a Python-first way to build editable tables, interactive views, a policy interface, and downloadable reports without requiring a separate frontend stack.

## Performance note

The project pitch notes report a solve time of under two seconds for the described example and approximately 0.1 seconds for the graph-coloring step. Treat these as project-reported results for that dataset and environment, not as universal performance guarantees. Benchmark the version in your repository using the target institution's data and deployment hardware.

## Current scope and future improvements

The supplied project material focuses on the example university scheduling scenario and its stated constraints. Before deploying in a real institution, validate the input schemas, policy interpretation, solver feasibility, disruption-repair behavior, and export contents against that institution's official rules. Additional useful improvements include automated tests for every hard constraint, versioned sample datasets, a documented CSV data dictionary, and reproducible benchmark reports.

## Contributing

Contributions are welcome. For changes to scheduling logic, include tests covering the affected hard constraints and ensure that the post-solve audit still checks the updated behavior.

## License

Add a license before making this repository public. No license was specified in the supplied project material.

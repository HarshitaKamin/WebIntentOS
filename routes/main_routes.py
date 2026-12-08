"""
routes/main_routes.py — Landing page, Dashboard, Architecture overview & Judge Demo Mode routes.
"""

from flask import Blueprint, g, redirect, render_template, url_for

from routes import admin_required, login_required
from services.academic_service import get_dashboard_analytics
from services.execution_validator import get_user_permissions

main_bp = Blueprint("main", __name__)

JUDGE_DEMO_SCENARIOS = [
    {
        "id": "att_below_75",
        "title": "Attendance Shortage (< 75%)",
        "prompt": "Find students with attendance below 75%.",
        "category": "Attendance Governance",
        "expected_intent": "FILTER_ATTENDANCE",
        "explanation": "Identifies all students across Semesters 5 & 6 whose cumulative attendance falls below the 75% minimum threshold.",
    },
    {
        "id": "failed_gt_2",
        "title": "Critical Failures (> 2 Subjects)",
        "prompt": "Find students who failed more than two subjects.",
        "category": "Academic Risk",
        "expected_intent": "FIND_FAILED_STUDENTS",
        "explanation": "Computes subject-level pass/fail performance and isolates high-risk students failing more than two subjects.",
    },
    {
        "id": "sem_performance",
        "title": "Semester-Wise Performance",
        "prompt": "Show semester-wise student performance.",
        "category": "Cohort Analytics",
        "expected_intent": "VIEW_SEMESTER_PERFORMANCE",
        "explanation": "Aggregates semester averages across marks, attendance, pass rates, and low-attendance counts in one parallel DAG.",
    },
    {
        "id": "marks_below_50",
        "title": "Marks Threshold (< 50%)",
        "prompt": "Find students with marks below 50.",
        "category": "Marks Filtering",
        "expected_intent": "FILTER_MARKS",
        "explanation": "Evaluates average scores from the Marks database and filters students performing below 50%.",
    },
    {
        "id": "academic_report_pdf",
        "title": "Academic Performance Report (PDF)",
        "prompt": "Generate academic performance report as PDF.",
        "category": "Verified Export",
        "expected_intent": "GENERATE_MARKS_REPORT",
        "explanation": "Prepares a verified student academic dataset (medium risk) and enables downloadable PDF & CSV exports.",
    },
    {
        "id": "compare_att_marks",
        "title": "Compare Attendance & Marks",
        "prompt": "Compare attendance and marks.",
        "category": "Correlation Analysis",
        "expected_intent": "COMPARE_ATTENDANCE_AND_MARKS",
        "explanation": "Runs parallel attendance and marks evaluation branches and classifies students by attendance-marks risk cohort.",
    },
]


@main_bp.route("/")
def index():
    """Render SaaS landing page for visitors, or redirect signed-in users to dashboard."""
    if g.get("current_user") is not None:
        return redirect(url_for("main.dashboard"))
    return render_template("landing.html", is_landing=True)


@main_bp.route("/overview")
def overview():
    """Publicly accessible architecture & platform overview page."""
    return render_template("landing.html", is_landing=True, active_page="overview")


@main_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    """Render the main IntentFlow academic administration dashboard."""
    analytics = get_dashboard_analytics(g.current_user)

    return render_template(
        "dashboard.html",
        metrics=analytics["metrics"],
        charts=analytics["charts"],
        recent_activities=analytics["recent_activities"],
        active_page="dashboard",
    )


@main_bp.route("/demo")
@login_required
@admin_required
def demo_mode():
    """Render authenticated Judge Demo Mode with 6 guided real-DB scenarios."""
    user_permissions = sorted(get_user_permissions(g.current_user))
    return render_template(
        "demo.html",
        scenarios=JUDGE_DEMO_SCENARIOS,
        user_permissions=user_permissions,
        active_page="demo",
    )

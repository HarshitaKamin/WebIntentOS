"""
services/intent_registry.py — Registry of supported IntentFlow intents and metadata.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class IntentDefinition:
    """Declarative specification for a supported application intent."""

    name: str
    description: str
    required_parameters: tuple[str, ...] = ()
    optional_parameters: tuple[str, ...] = ()
    requires_one_of: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()
    validation_rules: tuple[str, ...] = ()


SUPPORTED_INTENTS: dict[str, IntentDefinition] = {
    "SEARCH_STUDENTS": IntentDefinition(
        name="SEARCH_STUDENTS",
        description="Search students by name, USN, or general keyword.",
        optional_parameters=("student_name", "usn", "semester", "branch", "section"),
        examples=(
            "Search for student Aarav Sharma.",
            "Find student 1IF23CS001.",
            "Show all students.",
        ),
        validation_rules=("If USN is provided, it must match alphanumeric USN format.",),
    ),
    "FILTER_STUDENTS": IntentDefinition(
        name="FILTER_STUDENTS",
        description="Filter students by academic attributes such as semester, branch, or section.",
        requires_one_of=("semester", "branch", "section"),
        optional_parameters=("semester", "branch", "section"),
        examples=(
            "Show 5th semester CSE students.",
            "List 6th sem section A students.",
        ),
        validation_rules=("Semester must be between 1 and 8.",),
    ),
    "VIEW_STUDENT": IntentDefinition(
        name="VIEW_STUDENT",
        description="Open and view the complete profile of a specific student.",
        requires_one_of=("usn", "student_name"),
        optional_parameters=("usn", "student_name"),
        examples=(
            "Show profile of student 1RV23CS001.",
            "View student Aarav Sharma.",
        ),
        validation_rules=("Requires either student USN or student name.",),
    ),
    "FILTER_MARKS": IntentDefinition(
        name="FILTER_MARKS",
        description="Filter student marks by score threshold, operator, subject, semester, or branch.",
        optional_parameters=(
            "marks_threshold",
            "comparison_operator",
            "subject_code",
            "subject_name",
            "semester",
            "branch",
        ),
        examples=(
            "Show students who scored above 80% in BCS501.",
            "Filter 5th semester marks below 40.",
        ),
        validation_rules=("Marks threshold must be between 0 and 100.",),
    ),
    "FIND_FAILED_STUDENTS": IntentDefinition(
        name="FIND_FAILED_STUDENTS",
        description="Identify students who failed one or more subjects based on the passing threshold.",
        optional_parameters=(
            "failed_subject_count",
            "comparison_operator",
            "semester",
            "branch",
            "subject_code",
            "marks_threshold",
        ),
        examples=(
            "Find students who failed more than two subjects.",
            "Show failed students in 5th semester CSE.",
        ),
        validation_rules=("Failed subject count cannot be negative.",),
    ),
    "VIEW_SUBJECT": IntentDefinition(
        name="VIEW_SUBJECT",
        description="View details for a specific academic subject.",
        requires_one_of=("subject_code", "subject_name"),
        optional_parameters=("subject_code", "subject_name", "semester", "branch"),
        examples=(
            "Show details of subject BCS501.",
            "View Computer Networks subject.",
        ),
        validation_rules=("Requires subject code or subject name.",),
    ),
    "SEARCH_SUBJECTS": IntentDefinition(
        name="SEARCH_SUBJECTS",
        description="Search or list curriculum subjects by semester, branch, or keyword.",
        optional_parameters=("semester", "branch", "subject_code", "subject_name"),
        examples=(
            "Show 5th semester CSE subjects.",
            "List all subjects.",
        ),
        validation_rules=("Semester must be between 1 and 8.",),
    ),
    "FILTER_ATTENDANCE": IntentDefinition(
        name="FILTER_ATTENDANCE",
        description="Filter student attendance records using percentage thresholds and comparison operators.",
        required_parameters=("attendance_threshold",),
        optional_parameters=("comparison_operator", "semester", "branch", "section", "subject_code"),
        examples=(
            "Show 5th semester CSE students with attendance below 75%.",
            "Find students whose attendance is under 75 percent.",
        ),
        validation_rules=("Attendance threshold must be between 0 and 100.",),
    ),
    "FIND_LOW_ATTENDANCE": IntentDefinition(
        name="FIND_LOW_ATTENDANCE",
        description="Find students with low attendance using an explicit or configured default threshold.",
        optional_parameters=("attendance_threshold", "comparison_operator", "semester", "branch"),
        examples=(
            "Who has low attendance?",
            "Show low attendance students in 5th semester.",
        ),
        validation_rules=("Uses configured default threshold (75%) when omitted.",),
    ),
    "VIEW_STUDENT_MARKS": IntentDefinition(
        name="VIEW_STUDENT_MARKS",
        description="View subject-wise marks for a specific student.",
        requires_one_of=("usn", "student_name"),
        optional_parameters=("usn", "student_name", "semester", "subject_code"),
        examples=(
            "Show marks of student 1RV23CS001.",
            "View marks for Aarav Sharma.",
        ),
        validation_rules=("Requires student USN or student name.",),
    ),
    "VIEW_STUDENT_ATTENDANCE": IntentDefinition(
        name="VIEW_STUDENT_ATTENDANCE",
        description="View subject-wise attendance for a specific student.",
        requires_one_of=("usn", "student_name"),
        optional_parameters=("usn", "student_name", "semester", "subject_code"),
        examples=(
            "Show attendance of student 1IF23CS001.",
            "Check attendance for Rohan Kulkarni.",
        ),
        validation_rules=("Requires student USN or student name.",),
    ),
    "GENERATE_STUDENT_REPORT": IntentDefinition(
        name="GENERATE_STUDENT_REPORT",
        description="Generate a structured student directory or individual student academic report.",
        optional_parameters=("report_format", "usn", "student_name", "semester", "branch", "section"),
        examples=(
            "Generate a PDF student report for 5th semester CSE.",
            "Export student report for 1RV23CS001 as CSV.",
        ),
        validation_rules=("Requires either a target student or explicit scope/filter.",),
    ),
    "GENERATE_MARKS_REPORT": IntentDefinition(
        name="GENERATE_MARKS_REPORT",
        description="Generate a PDF or CSV marks report for students or subjects.",
        optional_parameters=(
            "report_format",
            "semester",
            "branch",
            "subject_code",
            "marks_threshold",
            "failed_subject_count",
            "comparison_operator",
        ),
        examples=(
            "Generate a CSV marks report for 5th semester CSE.",
            "Export failed students marks report as PDF.",
        ),
        validation_rules=("Requires a scope or filter when ambiguous.",),
    ),
    "GENERATE_ATTENDANCE_REPORT": IntentDefinition(
        name="GENERATE_ATTENDANCE_REPORT",
        description="Generate a PDF or CSV attendance report filtered by threshold, semester, or all students.",
        optional_parameters=(
            "report_format",
            "attendance_threshold",
            "comparison_operator",
            "semester",
            "branch",
            "subject_code",
        ),
        examples=(
            "Generate a PDF report of students with attendance below 75%.",
            "Generate an attendance report for all 5th semester CSE students.",
        ),
        validation_rules=(
            "Clarifies whether to include all students or a threshold filter if neither is specified.",
        ),
    ),
    "NAVIGATE_TO_PAGE": IntentDefinition(
        name="NAVIGATE_TO_PAGE",
        description="Navigate the administrator directly to a specific module page.",
        required_parameters=("target_page",),
        optional_parameters=("target_page",),
        examples=(
            "Open the students page.",
            "Go to attendance management.",
        ),
        validation_rules=("Target page must map to a supported application route.",),
    ),
    "SHOW_DASHBOARD": IntentDefinition(
        name="SHOW_DASHBOARD",
        description="Open or return to the main administration dashboard.",
        optional_parameters=(),
        examples=(
            "Open the dashboard.",
            "Show main dashboard.",
        ),
        validation_rules=(),
    ),
    "VIEW_SEMESTER_PERFORMANCE": IntentDefinition(
        name="VIEW_SEMESTER_PERFORMANCE",
        description="Aggregate and display semester-wise academic performance (marks, attendance, pass/fail counts).",
        optional_parameters=("semester", "branch"),
        examples=(
            "Show semester-wise student performance.",
            "Compare performance across semesters.",
        ),
        validation_rules=("Optional semester must be between 1 and 8.",),
    ),
    "COMPARE_ATTENDANCE_AND_MARKS": IntentDefinition(
        name="COMPARE_ATTENDANCE_AND_MARKS",
        description="Compare student attendance percentages side-by-side against academic marks performance.",
        optional_parameters=("semester", "branch", "section"),
        examples=(
            "Compare attendance and marks.",
            "Show attendance vs marks for 5th semester CSE.",
        ),
        validation_rules=("Optional semester must be between 1 and 8.",),
    ),
}


def get_intent_definition(intent_name: str) -> IntentDefinition | None:
    """Return the IntentDefinition for `intent_name`, or None."""
    return SUPPORTED_INTENTS.get(intent_name)


def list_supported_intents() -> list[dict]:
    """Serialize all supported intents for the API and documentation."""
    return [
        {
            "name": item.name,
            "description": item.description,
            "required_parameters": list(item.required_parameters),
            "optional_parameters": list(item.optional_parameters),
            "requires_one_of": list(item.requires_one_of),
            "examples": list(item.examples),
            "validation_rules": list(item.validation_rules),
        }
        for item in SUPPORTED_INTENTS.values()
    ]

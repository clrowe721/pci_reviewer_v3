import streamlit as st
import altair as alt
from pathlib import Path
import tempfile
import os
import sys
import shutil
import pandas as pd
import json
from datetime import datetime

# Add parent directory to path to allow importing pci_document_review_v3
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import the reviewer
from pci_document_review_v3 import PCIDocumentReviewerV3

# ===============================
# PAGE CONFIG
# ===============================
st.set_page_config(
    page_title="PCI DSS 4.0.1 Document Review",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ===============================
# HEADER
# ===============================
st.title("🔐 PCI DSS 4.0.1 Document Review System")
st.caption(
    "Automated evidence mapping and gap analysis using PCI DSS guidance as the source of truth"
)

st.divider()

# ===============================
# SETUP DEFAULTS
# ===============================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Data is in the parent directory
DATA_DIR = os.path.join(os.path.dirname(BASE_DIR), 'data')
DEFAULT_CONTROLS = None
DEFAULT_GUIDANCE = None

# Check for default files
possible_controls = [
    os.path.join(DATA_DIR, 'PCI_document_review_controls.xlsx'),
    os.path.join(DATA_DIR, 'PCI document review controls.xlsx'),
    'PCI_document_review_controls.xlsx',
]
possible_guidance = [
    os.path.join(DATA_DIR, 'PCI-DSS-v4_0_1.pdf'),
    'PCI-DSS-v4_0_1.pdf',
]

for p in possible_controls:
    if os.path.exists(p):
        DEFAULT_CONTROLS = p
        break

for p in possible_guidance:
    if os.path.exists(p):
        DEFAULT_GUIDANCE = p
        break

# ===============================
# SIDEBAR – INPUTS
# ===============================
with st.sidebar:
    st.header("📂 Inputs")

    st.markdown("### Controls")
    if DEFAULT_CONTROLS:
        use_default_controls = st.checkbox(f"Use default: {os.path.basename(DEFAULT_CONTROLS)}", value=True)
    else:
        use_default_controls = False

    controls_file = st.file_uploader(
        "Upload PCI Controls Excel (.xlsx)",
        type=["xlsx"],
        help="Upload the PCI DSS control matrix",
        disabled=use_default_controls
    )

    st.markdown("### Guidance")
    if DEFAULT_GUIDANCE:
        use_default_guidance = st.checkbox(f"Use default: {os.path.basename(DEFAULT_GUIDANCE)}", value=True)
    else:
        use_default_guidance = False

    guidance_pdf = st.file_uploader(
        "Upload PCI DSS 4.0.1 Guidance PDF (optional)",
        type=["pdf"],
        help="Official PCI DSS guidance used as source of truth",
        disabled=use_default_guidance
    )

    st.markdown("### Evidence")
    evidence_files = st.file_uploader(
        "Evidence Documents (PDF / DOCX)",
        type=["pdf", "docx"],
        accept_multiple_files=True,
        help="Policies, procedures, diagrams, logs, reports",
    )

    st.divider()

    st.subheader("⚙️ Review Options")

    min_score = st.slider(
        "Minimum relevance score",
        min_value=0.1,
        max_value=0.8,
        value=0.3,
        step=0.05,
    )

    use_semantic = st.checkbox(
        "Enable semantic matching (Local AI)",
        value=True,
        help="Uses local sentence transformers for semantic similarity (no external API calls)",
    )

    requirements_filter = st.text_input(
        "Limit to requirement numbers (optional)",
        placeholder="e.g. 1 2 12",
        help="Space-separated PCI requirement numbers",
    )

    run_review = st.button(
        "🚀 Run PCI Review",
        type="primary",
        use_container_width=True,
    )

# ===============================
# TEMP FILE HANDLING
# ===============================
def save_uploaded_file(uploaded_file):
    suffix = Path(uploaded_file.name).suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded_file.read())
    tmp.close()
    return tmp.name

# ===============================
# MAIN LOGIC
# ===============================

# 1. Check if we have results in session state
has_results = 'results' in st.session_state and st.session_state['results']

# 2. If no results and run not clicked, show prompt
if not has_results and not run_review:
    st.info("Upload inputs and click **Run PCI Review** to begin.")
    st.stop()

# 3. If run clicked, execute review
if run_review:
    # Validation
    if not (controls_file or use_default_controls):
        st.error("Controls Excel is required.")
        st.stop()

    if not evidence_files:
        st.error("At least one evidence document is required.")
        st.stop()
        
    # Progress Area
    progress_bar = st.progress(0)
    status_text = st.empty()
    status_text.info("Initializing reviewer...")

    try:
        with st.spinner("Preparing files..."):
            # Handle Controls
            if use_default_controls and DEFAULT_CONTROLS:
                controls_path = DEFAULT_CONTROLS
            else:
                controls_path = save_uploaded_file(controls_file)

            # Handle Guidance
            if use_default_guidance and DEFAULT_GUIDANCE:
                guidance_path = DEFAULT_GUIDANCE
            elif guidance_pdf:
                guidance_path = save_uploaded_file(guidance_pdf)
            else:
                guidance_path = None

            # Handle Evidence
            evidence_paths = [save_uploaded_file(f) for f in evidence_files]
        
        # Initialize Reviewer
        reviewer = PCIDocumentReviewerV3(
            controls_path,
            guidance_pdf=guidance_path,
            use_semantic=use_semantic
        )

        # Load Documents
        status_text.info(f"Parsing {len(evidence_paths)} evidence documents...")
        for i, path in enumerate(evidence_paths):
            progress_val = int(10 + (20 * (i + 1) / len(evidence_paths)))
            progress_bar.progress(progress_val)
            reviewer.load_document(path)

        # Parse requirements filter
        reqs = None
        if requirements_filter.strip():
            reqs = requirements_filter.strip().split()

        # Callback for progress
        def progress_callback(current, total, result):
            pct = int(30 + (70 * current / total))
            progress_bar.progress(pct)
            status_text.text(f"Reviewing control {current}/{total}: {result.pci_req_id}")

        # Run Review
        status_text.info("Analyzing controls against evidence...")
        results = reviewer.review_all_controls(
            min_score=min_score,
            requirements=reqs,
            progress_callback=progress_callback
        )
        
        progress_bar.progress(100)
        status_text.success("Review Complete!")

        # Store in session state to persist across reruns
        st.session_state['results'] = results
        st.session_state['reviewer'] = reviewer
        
    except Exception as e:
        st.error(f"An error occurred during review: {str(e)}")
        st.stop()

# 4. If we are here, we have results (either just run or from session)
results = st.session_state['results']
reviewer = st.session_state.get('reviewer')

# ===============================
# SUMMARY METRICS
# ===============================
st.divider()
st.subheader("📊 Compliance Overview")

if "status_filter_click" not in st.session_state:
    st.session_state.status_filter_click = None

# Calculate counts
status_labels = {
    "compliant": "Compliant",
    "partial": "Partial",
    "not_found": "Not Found",
    "manual_review": "Manual Review",
}
status_counts = {k: 0 for k in status_labels}
for r in results:
    if r.status in status_counts:
        status_counts[r.status] += 1

left, right = st.columns([3, 2], gap="large")

# LEFT: CLICKABLE SUMMARY METRICS
with left:
    metric_cols = st.columns(4)
    for idx, (status_key, label) in enumerate(status_labels.items()):
        with metric_cols[idx]:
            st.metric(label, status_counts[status_key])
            if st.button(f"View {label}", key=f"metric_{status_key}", use_container_width=True):
                st.session_state.status_filter_click = status_key
                st.rerun()

# RIGHT: CLICKABLE PIE CHART
with right:
    pie_df = pd.DataFrame({
        "Status": [status_labels[k] for k in status_labels],
        "Count": [status_counts[k] for k in status_labels],
        "StatusKey": list(status_labels.keys()),
    })

    pie_select = alt.selection_point(fields=["StatusKey"])

    pie_chart = (
        alt.Chart(pie_df)
        .mark_arc(innerRadius=60)
        .encode(
            theta="Count:Q",
            color=alt.Color(
                "Status:N",
                scale=alt.Scale(
                    domain=["Compliant", "Partial", "Not Found", "Manual Review"],
                    range=["#28a745", "#ffc107", "#dc3545", "#6c757d"],
                ),
                legend=alt.Legend(title="Status"),
            ),
            tooltip=["Status", "Count"],
            opacity=alt.condition(
                pie_select,
                alt.value(1.0),
                alt.value(0.4),
            ),
        )
        .add_params(pie_select)
        .properties(height=260)
    )

    pie_event = st.altair_chart(pie_chart, use_container_width=True, on_select="rerun")

    # Capture pie click
    if pie_event.selection and pie_event.selection.get(pie_select.name):
        try:
            selected_data = pie_event.selection[pie_select.name]
            if selected_data:
                st.session_state.status_filter_click = selected_data[0]["StatusKey"]
            else:
                if st.session_state.status_filter_click is not None:
                    st.session_state.status_filter_click = None
        except (IndexError, KeyError):
            st.session_state.status_filter_click = None
    elif pie_event.selection is not None and not pie_event.selection.get(pie_select.name):
         st.session_state.status_filter_click = None

# ACTIVE FILTER INDICATOR
if st.session_state.status_filter_click:
    st.info(
        f"🔎 Showing **{status_labels[st.session_state.status_filter_click]}** controls",
        icon="🎯",
    )
    if st.button("Clear status filter"):
        st.session_state.status_filter_click = None
        st.rerun()


st.divider()
st.subheader("🧭 Control Family Navigation")

if 'selected_family' not in st.session_state:
    st.session_state.selected_family = None

family_cols = st.columns(12)

# Count controls per family to show in buttons if needed, or just for logic
# Currently just using logic to filter later

for i in range(1, 13):
    fam_str = str(i)
    # Check if this family is currently selected to style it differently or just make it clickable
    if family_cols[i - 1].button(
        f"Req {i}",
        use_container_width=True,
        type="primary" if st.session_state.selected_family == fam_str else "secondary"
    ):
        # Toggle: if already selected, deselect; otherwise select
        if st.session_state.selected_family == fam_str:
            st.session_state.selected_family = None
        else:
            st.session_state.selected_family = fam_str
        st.rerun()

st.caption(
    "Select a requirement family to filter controls (e.g., Req 1 = Network Security). Click again to deselect."
)

# ===============================
# FILTERS
# ===============================
st.divider()
st.subheader("🔍 Controls")

filter_cols = st.columns([2, 2, 2, 4])

with filter_cols[0]:
    status_filter = st.selectbox(
        "Status",
        ["All", "Compliant", "Partial", "Not Found", "Manual Review"],
        key="status_select"
    )

with filter_cols[1]:
    min_confidence = st.slider(
        "Min confidence",
        0.0,
        1.0,
        0.0,
        0.05,
        key="conf_slider"
    )

with filter_cols[2]:
    max_controls = st.selectbox(
        "Show",
        [25, 50, 100, "All"],
        key="max_select"
    )

with filter_cols[3]:
    search_term = st.text_input(
        "Search controls",
        placeholder="e.g. firewall, logging, encryption",
        key="search_input"
    )

# ===============================
# RESULTS LIST
# ===============================
filtered_results = results

# Apply Status Filter
if st.session_state.get('status_filter_click'):
    filtered_results = [
        r for r in filtered_results 
        if r.status == st.session_state.status_filter_click
    ]
elif status_filter != "All":
    target_status = status_filter.lower().replace(" ", "_")
    filtered_results = [r for r in filtered_results if r.status == target_status]

# Apply Family Filter
if st.session_state.get('selected_family'):
    fam = st.session_state.selected_family
    # Logic: pci_req_id starts with "fam." e.g. "1." or is exactly "fam"
    filtered_results = [
        r for r in filtered_results 
        if r.pci_req_id.startswith(f"{fam}.") or r.pci_req_id == fam
    ]

# Apply Confidence Filter
filtered_results = [r for r in filtered_results if r.confidence_score >= min_confidence]

# Apply Search Filter
if search_term:
    term = search_term.lower()
    filtered_results = [
        r for r in filtered_results 
        if term in r.pci_req_id.lower() or term in r.description.lower()
    ]

# Limit Display
display_count = len(filtered_results)
if max_controls != "All":
    filtered_results = filtered_results[:int(max_controls)]

st.markdown(f"**Showing {len(filtered_results)} of {display_count} matching controls**")

for result in filtered_results:
    status_emoji = {
        'compliant': '🟢',
        'partial': '🟡',
        'not_found': '🔴',
        'manual_review': '⚪'
    }.get(result.status, '❓')
    
    status_label = result.status.replace('_', ' ').title()
    
    with st.expander(f"{status_emoji} {result.pci_req_id} – {result.description[:80]}...", expanded=False):
        st.markdown(f"**Full Requirement:** {result.description}")
        
        col_res1, col_res2 = st.columns(2)
        col_res1.markdown(f"**Status:** {status_emoji} {status_label}")
        col_res2.progress(result.confidence_score, text=f"Confidence: {result.confidence_score:.0%}")
        
        if result.guidance_summary:
            st.info(f"**Guidance Purpose:** {result.guidance_summary}")
        
        if result.evidence_excerpts:
            st.markdown("### 📄 Evidence")
            for evidence in result.evidence_excerpts[:3]:
                st.markdown(
                    f"""
                    - **{evidence.document_name}** (Page {evidence.page_number}, Score: {evidence.relevance_score:.0%})
                    - *"{evidence.excerpt_text[:200]}..."*
                    - **Alignment:** {evidence.guidance_alignment}
                    """
                )
        else:
            st.markdown("No evidence found.")
            
        if result.gaps_identified:
            st.markdown("### ⚠️ Gaps Identified")
            for gap in result.gaps_identified:
                st.warning(gap)

# ===============================
# REPORT DOWNLOADS
# ===============================
st.divider()
st.subheader("📥 Reports")

# Generate temporary report files
if 'reviewer' in st.session_state:
    with tempfile.TemporaryDirectory() as tmpdirname:
        # Excel
        excel_path = os.path.join(tmpdirname, "report.xlsx")
        st.session_state['reviewer'].generate_report(excel_path, 'xlsx')
        with open(excel_path, "rb") as f:
            st.download_button("⬇️ Excel (.xlsx)", f, "pci_review_report.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        
        # JSON
        json_path = os.path.join(tmpdirname, "report.json")
        st.session_state['reviewer'].generate_report(json_path, 'json')
        with open(json_path, "rb") as f:
            st.download_button("⬇️ JSON (.json)", f, "pci_review_report.json", "application/json")
            
        # HTML
        html_path = os.path.join(tmpdirname, "report.html")
        st.session_state['reviewer'].generate_report(html_path, 'html')
        with open(html_path, "rb") as f:
            st.download_button("⬇️ HTML (.html)", f, "pci_review_report.html", "text/html")
            
        # DOCX
        docx_path = os.path.join(tmpdirname, "report.docx")
        st.session_state['reviewer'].generate_report(docx_path, 'docx')
        with open(docx_path, "rb") as f:
            st.download_button("⬇️ Word (.docx)", f, "pci_review_report.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

st.caption(
    "Reports are generated using the same logic as the CLI version."
)


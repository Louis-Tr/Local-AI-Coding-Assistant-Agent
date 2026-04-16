import streamlit as st

st.set_page_config(
    page_title="Prompt Optimizer",
    page_icon="🧠",
    layout="wide",
)

if "answer" not in st.session_state:
    st.session_state.answer = ""

st.title("Prompt Optimizer")
st.caption("Enter a prompt, optimize it, and get an answer.")

with st.sidebar:
    st.header("Settings")
    task_type = st.selectbox(
        "Task Type",
        ["general", "coding", "analysis", "rewrite", "agent"],
        index=0,
    )
    optimize_first = st.checkbox("Optimize prompt first", value=True)

prompt = st.text_area(
    "Enter your prompt",
    placeholder="Type your prompt here...",
    height=220,
)

col1, col2 = st.columns([1, 1])

with col1:
    run = st.button("Run", use_container_width=True)

with col2:
    clear = st.button("Clear", use_container_width=True)

if clear:
    st.session_state.answer = ""
    st.rerun()

if run:
    if not prompt.strip():
        st.warning("Please enter a prompt.")
    else:
        optimized_prompt = prompt
        if optimize_first:
            optimized_prompt = f"[Optimized for {task_type}]\n{prompt}"

        st.subheader("Optimized Prompt")
        st.code(optimized_prompt, language="text")

        st.session_state.answer = (
            f"Demo answer:\n\n"
            f"Task Type: {task_type}\n"
            f"Optimize First: {optimize_first}\n\n"
            f"Original Prompt:\n{prompt}"
        )

if st.session_state.answer:
    st.subheader("Answer")
    st.write(st.session_state.answer)
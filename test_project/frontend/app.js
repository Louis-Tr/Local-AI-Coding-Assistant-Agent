const API_BASE = "http://localhost:8000";
const taskForm = document.getElementById("task-form");
const titleInput = document.getElementById("title");
const taskList = document.getElementById("task-list");

async function fetchTasks() {
  const response = await fetch(`${API_BASE}/tasks`);
  const tasks = await response.json();

  taskList.innerHTML = "";
  tasks.forEach((task) => {
    const li = document.createElement("li");
    li.textContent = `#${task.id} ${task.title}`;
    taskList.appendChild(li);
  });
}

async function createTask(title) {
  await fetch(`${API_BASE}/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
}

taskForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await createTask(titleInput.value.trim());
  titleInput.value = "";
  fetchTasks();
});

fetchTasks();

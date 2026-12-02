# teachingSemicon 🔬

**AI-powered Semiconductor Teaching Assistant**

`teachingSemicon` is an AI-powered teaching assistant designed to help students learn about semiconductor materials through natural-language interaction, materials data and machine-learning tools.

The project combines a large language model (Gemini) with Python-based tools to retrieve and analyse semiconductor information. The goal is to make semiconductor concepts and material properties easier for students to explore and understand.

## 🎯 Project Goals

- Help students understand semiconductor materials and their properties.
- Allow students to ask questions using natural language.
- Retrieve information from a structured semiconductor materials database.
- Explore and compare different semiconductor materials.
- Predict semiconductor band-gap values using machine learning.
- Present information and results in a student-friendly way.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Gemini API | Natural-language understanding and AI-generated explanations |
| Pandas | Data loading and tabular data processing |
| NumPy | Numerical computation |
| Matplotlib | Data visualisation |
| Scikit-learn (`sklearn`) | Machine learning and band-gap prediction |
| Matminer | Materials science data tools and processing |
| Pymatgen | Materials science data, compositions and structures |
| SciPy | Scientific and numerical computing |

## 📁 Project Structure

```text
teachingSemicon/
│
├── database/
│   └── materials.csv
│
├── main.py
├── predictor.py
│
├── requirements.txt
├── .env
├── .gitignore
└── README.md
```

### Main Components

- **`main.py`** – Main entry point of the application. Coordinates the AI assistant and its Python tools.
- **`predictor.py`** – Contains the machine-learning functionality for semiconductor band-gap prediction using Scikit-learn.
- **`database/materials.csv`** – Stores semiconductor materials information and properties.
- **`requirements.txt`** – Lists the Python dependencies required to set up the project.
- **`.env`** – Stores API credentials and other environment variables. This file is kept private and is not uploaded to GitHub.

## ⚙️ Installation

### 1. Clone the repository

```bash
git clone <repository-url>
cd teachingSemicon
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the environment

For Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure the API key

Create a `.env` file in the project directory and add your Gemini API key:

```env
GEMINI_API_KEY=your_api_key_here
```

Keep your API key private. Never upload `.env` to GitHub.

### 6. Run the application

```bash
python main.py
```

## 🧠 How It Works

The project is designed around cooperation between AI and Python:

1. A student submits a question or request.
2. Gemini interprets the student's request.
3. Python tools retrieve or process relevant semiconductor data.
4. Machine-learning functionality can be used for band-gap prediction.
5. Gemini explains the retrieved information or results in a student-friendly way.

The design separates data processing from natural-language explanation, allowing each component to focus on its own task.

## 🚧 Development Status

This project is currently under development.

The main development areas include:

- Improving the AI assistant's ability to understand student requests.
- Connecting Python tools with the Gemini API.
- Developing reliable semiconductor material retrieval.
- Improving machine-learning band-gap prediction.
- Adding student-friendly visualisations and interactions.
- Exploring online deployment so students can access the assistant without installing the project locally.

## 🔒 Security

- API keys are stored in `.env`.
- Virtual environments are kept locally.
- `.env`, virtual environments and Python cache files should not be committed to GitHub.

## 👨‍💻 Project

**Project name:** teachingSemicon

**Description:** AI-powered semiconductor teaching assistant

**Main focus:** Artificial intelligence, semiconductor materials and machine learning.
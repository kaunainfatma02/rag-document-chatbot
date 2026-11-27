"""Generate the sample PDFs used for demos and automated tests.

Each fact lives on a known page so citation accuracy can be checked:
  python sample_documents/generate_samples.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent

DOCS: dict[str, list[tuple[str, list[str]]]] = {
    "Placement_Assignment.pdf": [
        ("Placement Assignment 2026 - Overview", [
            "This document describes the hands-on technical assignment for the 2026 campus placement drive "
            "run by Nimbus Analytics. Candidates build a document question-answering application and present it "
            "during a technical evaluation.",
            "The assignment evaluates practical coding skills, backend development, integration with large "
            "language model APIs, retrieval-augmented generation, database design and deployment.",
        ]),
        ("Timeline and Submission", [
            "The assignment is released on 20 November 2026. The submission deadline is Saturday, 28 November "
            "2026 at 10:00 AM IST. Late submissions are not evaluated.",
            "Shortlisted candidates are invited to a 45-minute technical interview, which is followed by a "
            "20-minute HR discussion. Interview results are shared within five working days.",
        ]),
        ("Technology Requirements", [
            "The frontend must be built with Next.js and deployed on Vercel. The backend must use Python with "
            "FastAPI and be deployed on Railway.",
            "Documents and vectors are stored in Supabase PostgreSQL with the pgvector extension, and original "
            "files are kept in Supabase Storage. Either the OpenAI API or the Google Gemini API may be used.",
        ]),
        ("Eligibility Criteria", [
            "Candidates must have a bachelor's degree in Computer Science or a related discipline such as "
            "Information Technology or Electronics.",
            "A minimum cumulative grade point average (CGPA) of 7.0 on a 10-point scale is required. Candidates "
            "must not have more than one academic gap year.",
        ]),
        ("Evaluation Criteria", [
            "Submissions are scored out of 100 points: RAG pipeline correctness carries 35 points, code quality "
            "and architecture 25 points, deployment 15 points, user interface 15 points, and documentation and "
            "testing 10 points.",
            "A chatbot that sends questions directly to an LLM without document retrieval receives zero points "
            "for the RAG pipeline criterion.",
        ]),
    ],
    "Eligibility_Guidelines.pdf": [
        ("Eligibility Guidelines - Introduction", [
            "These guidelines apply to every applicant for the Nimbus Analytics Graduate Engineer Trainee "
            "programme. They complement the placement assignment brief.",
        ]),
        ("Academic Eligibility", [
            "Applicants must belong to the 2025 or 2026 graduating batch. Applicants must have no active "
            "backlogs at the time of joining.",
            "A minimum of 60 percent marks is required in Class 10 and Class 12 examinations.",
        ]),
        ("Stipend and Benefits", [
            "Selected trainees receive a monthly stipend of INR 35,000 during the six-month training period. "
            "A one-time relocation allowance of INR 20,000 is paid on joining.",
            "Trainees who complete training successfully are offered a full-time role with an annual package of "
            "INR 9.5 lakh.",
        ]),
    ],
    "Remote_Work_Policy.pdf": [
        ("Remote Work Policy", [
            "Employees may work remotely up to three days per week with manager approval. Core collaboration "
            "hours are 11:00 AM to 4:00 PM IST, during which employees must be reachable.",
            "Each remote employee receives a one-time home office equipment allowance of USD 500.",
        ]),
        ("", []),  # intentionally blank page: tests empty-page handling + page-number preservation
        ("Information Security", [
            "Company laptops must use full-disk encryption, and all access to internal systems must go through "
            "the corporate VPN. Public Wi-Fi may only be used together with the VPN.",
            "Security incidents must be reported to the security team within 24 hours.",
        ]),
    ],
}


def build(name: str, pages: list[tuple[str, list[str]]], out_dir: Path = OUT) -> Path:
    styles = getSampleStyleSheet()
    path = out_dir / name
    story = []
    for i, (title, paragraphs) in enumerate(pages):
        if title:
            story.append(Paragraph(title, styles["Heading1"]))
            story.append(Spacer(1, 12))
        for p in paragraphs:
            story.append(Paragraph(p, styles["BodyText"]))
            story.append(Spacer(1, 10))
        if not title and not paragraphs:
            story.append(Spacer(1, 1))
        if i < len(pages) - 1:
            story.append(PageBreak())
    SimpleDocTemplate(str(path), pagesize=A4, title=name.removesuffix(".pdf")).build(story)
    return path


def main(out_dir: Path = OUT) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, pages in DOCS.items():
        print("wrote", build(name, pages, out_dir))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)

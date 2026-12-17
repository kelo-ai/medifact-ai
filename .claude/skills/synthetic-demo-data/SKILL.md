---
name: synthetic-demo-data
description: Use when generating or changing demo data.
---
# Synthetic demo data

- **Synthetic only — no real people.** Fictional clinics/labs ("Capital Diagnostics").
- Demo account: `demo@medifact.pk` / `Demo@12345`, Ayesha Khan, 1979-03-14, Female, B+, Islamabad,
  allergy Penicillin, conditions "Type 2 diabetes, Hypertension" (patient-entered).
- Files in `demo_data/`: rx1.png (Glucophage 1+0+1 x30d, Concor 1+0+0 x30d), rx2.png (Augmentin BD x5d, Panadol SOS,
  Gaviscon 10 ml TDS no duration), rx3.pdf (Lipitor 0+0+1 x3 months, text layer), lab_1..3.pdf (6 months apart).
- Images: white paper, clinic header, slight rotation (±2°) and Gaussian noise for preprocessing.
- 14 days dose history ~85% adherence. `scripts/reset_demo.py` wipes + regenerates.

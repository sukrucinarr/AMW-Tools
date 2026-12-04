"""Generate a small labelled noul dataset for calibration.

This is a TOY set. It exists so the calibration loop has something to fit on
today, and so you can see the machinery work end to end. Two deliberate
choices:

* The answers are unarguable - a text about football is not about astronomy.
  A calibration set with ambiguous labels teaches the model your labelling
  noise instead of fixing its bias.
* It is balanced, near 50/50 yes/no. On an imbalanced set the correction
  mostly learns "usually say no", which is a fact about the dataset rather
  than a fix for the model, and it will not transfer to your real questions.

A real one would be thousands of examples drawn from the actual decisions your
software makes. Building that is the real work; this is the placeholder.

Run:  .venv/bin/python eval/make_dataset.py
"""

import json
from pathlib import Path

# (topic, document)
DOCS = [
    ("cooking", "Heat the pan until the butter foams, then add the onions and cook them slowly for 20 minutes until they turn deep brown and sweet."),
    ("football", "United held on for a 2-1 win after the keeper tipped a late free kick onto the crossbar in the fifth minute of stoppage time."),
    ("astronomy", "The transit lasted 4 hours, and the dip in brightness suggested a planet roughly the radius of Neptune orbiting close to its star."),
    ("banking", "The wire transfer of 4,200 euro was rejected because the beneficiary IBAN did not match the account name on file, so the funds were returned."),
    ("medicine", "The patient presented with a persistent dry cough and a fever of 38.4 degrees; a chest x-ray was ordered before starting antibiotics."),
    ("programming", "The segfault came from dereferencing a pointer after the vector reallocated, so the iterator captured before push_back was already dangling."),
    ("weather", "A cold front will move through overnight, bringing heavy rain and gusts up to 60 kilometres an hour before clearing by midday."),
    ("music", "The second movement drops to a solo cello line, and the orchestra does not return until the key shifts back to the tonic 30 bars later."),
    ("gardening", "Prune the roses back to an outward facing bud in late winter, and mulch heavily once the ground has warmed in spring."),
    ("law", "The clause was held unenforceable because the restriction on trade extended well beyond what was reasonable to protect the employer's interest."),
    ("chemistry", "Add the acid dropwise over half an hour and keep the flask in an ice bath, because the reaction is strongly exothermic."),
    ("shipping", "The container cleared customs on the 12th but sat at the port for another 6 days waiting for an available truck to the depot."),
]

TOPICS = [topic for topic, _ in DOCS]

# Properties, each with an explicit list of the topics it is TRUE for. Sized so
# every property splits the 12 documents close to evenly.
PROPERTIES = [
    ("Does this text tell the reader to do something?",
     {"cooking", "gardening", "chemistry"}),
    ("Does this text describe something that went wrong or failed?",
     {"banking", "medicine", "programming", "shipping"}),
    ("Does this text contain a specific numeric figure?",
     {"cooking", "football", "astronomy", "banking", "medicine", "weather", "music", "shipping"}),
    ("Is this text about a natural science?",
     {"astronomy", "chemistry", "medicine", "weather"}),
    ("Does this text involve a sum of money or a commercial transaction?",
     {"banking", "shipping"}),
    ("Is this text describing a past event rather than a general rule?",
     {"football", "astronomy", "banking", "medicine", "programming", "shipping"}),
]


def build() -> list[dict]:
    rows: list[dict] = []

    for index, (topic, doc) in enumerate(DOCS):
        # One yes and one no per document, so topic questions are balanced.
        other = TOPICS[(index + 5) % len(TOPICS)]
        rows.append({"state": doc, "question": f"Is this text about {topic}?", "label": 1})
        rows.append({"state": doc, "question": f"Is this text about {other}?", "label": 0})

        for question, true_for in PROPERTIES:
            rows.append({"state": doc, "question": question, "label": int(topic in true_for)})

    return rows


if __name__ == "__main__":
    rows = build()
    out = Path(__file__).parent / "noul_dev.json"
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    yes = sum(r["label"] for r in rows)
    print(f"wrote {out} - {len(rows)} examples ({yes} yes / {len(rows) - yes} no)")

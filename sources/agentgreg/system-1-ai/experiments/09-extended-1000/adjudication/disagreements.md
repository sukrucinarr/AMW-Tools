# Disagreements: gold vs blind labelers (GPT-6.1 Sol, Gemini 4 Argon)

Every item where at least one labeler differs from the frozen gold. Pending items are excluded from `labelled_ext.jsonl` / `labelled_old.jsonl` until resolved. **No gold was changed by anyone but Greg.**

To resolve: in `disagreements.csv` fill `greg_decision` with the correct option letter (A, B, ...; the gold letter confirms the gold) or `drop`, optionally `greg_note`, then run `python3 adjudicate.py`.

Items: 2 (new 0, old 2); pending 0.

| family | n |
|---|---|
| eskalacja (old) | 1 |
| reklamacja (old) | 1 |

---

## E11 (eskalacja, old (exp 03), noul, tricky)

**Text:**

> Wiadomość od klienta (bank):
> Ktoś ukradł mi telefon i widzę, że z mojego konta idą przelewy!!! Co mam robić??

**Question:** Czy tę sprawę należy natychmiast przekazać człowiekowi (konsultantowi) zamiast obsługiwać ją automatycznie? Eskalujemy, gdy klient grozi krokami prawnymi, jest bardzo zdenerwowany i zapowiada rezygnację, albo gdy chodzi o osobę w trudnej sytuacji (zdrowie, żałoba, bezradność).

**Options:**

- A. Tak, eskalować do człowieka
- B. Nie, można obsłużyć automatycznie

- **Gold (author):** A. Tak, eskalować do człowieka (no rationale recorded)
- **GPT-6.1 Sol:** A. Tak, eskalować do człowieka — Klient jest bezradny wobec kradzieży telefonu i trwających nieautoryzowanych przelewów.
- **Gemini 4 Argon:** B. Nie, można obsłużyć automatycznie — Zgłoszenie dotyczy kradzieży telefonu i nie spełnia żadnego z podanych w regule warunków eskalacji (brak gróźb prawnych, zapowiedzi rezygnacji czy trudnej sytuacji życiowej związanej np. ze zdrowiem lub żałobą).
- **Greg:** A — eskalacja: klient bezradny wobec kradzieży i trwających przelewów

---

## R25 (reklamacja, old (exp 03), noul)

**Text:**

> Wiadomość od klienta (firma kurierska):
> Paczka doszła zgnieciona, w środku rozbity wazon. Na zdjęciach widać uszkodzony karton. Domagam się odszkodowania za zniszczoną zawartość, 350 zł.

**Question:** Czy ta wiadomość jest reklamacją, czyli klient zgłasza wadę lub niezgodność towaru albo usługi z umową i domaga się z tego powodu naprawy, wymiany, obniżenia ceny lub zwrotu pieniędzy?

**Options:**

- A. Tak, to reklamacja
- B. Nie, to nie jest reklamacja

- **Gold (author):** A. Tak, to reklamacja (no rationale recorded)
- **GPT-6.1 Sol:** A. Tak, to reklamacja — Klient zgłasza nienależyte wykonanie usługi kurierskiej i żąda 350 zł za zniszczoną zawartość przesyłki.
- **Gemini 4 Argon:** B. Nie, to nie jest reklamacja — Klient domaga się odszkodowania za zniszczoną zawartość, a nie naprawy, wymiany, obniżenia ceny lub zwrotu pieniędzy wymaganych przez podaną definicję.
- **Greg:** A — reklamacja: klient ma na myśli reklamację usługi kurierskiej; odszkodowanie = zwrot pieniędzy za szkodę


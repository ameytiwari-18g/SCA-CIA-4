# Setup (about 15 minutes plus model download)
1. Install Python 3.10+, Node.js LTS and Ollama (ollama.com).
2. `ollama pull llama3.2:3b` (about 2 GB).
3. Unzip, open a terminal in the folder: `pip install -r requirements.txt` then `python agent_service.py`. Leave it running.
4. Second terminal: `npx n8n`, then open http://localhost:5678
5. New workflow > menu > Import from File > n8n_workflow.json
6. Send Email Alert node: replace both YOUR_EMAIL values. Create an SMTP credential:
   host smtp.gmail.com, port 465, SSL on, user = your Gmail, password = a Google App Password (needs 2-step verification). Enter it yourself; never share it.
7. Test: click Execute workflow from "Demo Form", choose None. Check the email says "Decision source: Ollama ...".
8. For the 8 AM schedule and the public form URL, activate the workflow.

Troubleshooting
- Connection refused: agent_service.py is not running.
- "RULE-BASED FALLBACK": Ollama is not running, the model is not pulled, it timed out, or its answer failed validation.
- Node version error from npx n8n: install the Node version n8n asks for.
- Demo backup: screen-record one successful run.

# Viva questions
- **Why agentic?** It is triggered on its own, assesses state, branches, chooses among options, checks its own output, retries and acts. Honest limit: it is a bounded agent with a fixed graph, not free-form tool use.
- **n8n vs LangGraph?** n8n handles triggers, integration and email. LangGraph holds state, branching and the retry loop.
- **Why Ollama?** Local, no API fee, data stays on the machine. Trade-off: a 3B model is weaker and slower than large hosted models.
- **Why not let the LLM calculate?** Arithmetic must be repeatable and auditable.
- **Hallucination control?** JSON output, supplier IDs checked against the unblocked list, one retry, fallback. The LLM's free-text reasons are NOT verified.
- **Why synthetic data?** Refinery-level inventory is not public. Results show the method works, not real conditions.
- **Where do the weights and thresholds come from?** My assumptions; a business would calibrate them.
- **Weaknesses?** No grade compatibility, cargo sizes or capacity sharing across sites (several can be given the same supplier), no demand forecast, in-transit cargo is not netted off the shortfall.

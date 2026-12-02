# Fine-tuning pipeline

Create at least 300 `(idea, evidence, dimension)` training examples, split by idea (80/20),
and require at least 60 human-checked test examples. Train a 1B–3B open model with LoRA/QLoRA,
merge the adapter, quantify if needed, and serve behind `/score`, `/health`, and `/ready`.

Record base, fine-tuned and hosted-model agreement, valid JSON rate, real evidence-id rate,
latency and cost. Never commit model weights or credentials.

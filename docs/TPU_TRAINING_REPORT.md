# Mistral 7B free TPU experiment

## Run evidence

The Colab v5e-1 TPU run completed one supervised LoRA epoch using `mistralai/Mistral-7B-v0.3`. The base has 7,251,431,424 parameters; 3,407,872 were trainable. Training used 256 synthetic text examples, 32 validation examples and 48 held-out examples. Exact text overlap between splits was zero. These examples have not received independent expert review.

| Measurement | Result |
| --- | --- |
| Base held-out mean example loss | 2.0160937309 |
| Candidate validation loss | 0.0428662971 |
| Candidate held-out mean example loss | 0.0294737108 |
| Training, validation and saving elapsed | 130.8 seconds |
| Saved adapter verification | 128 tensors matched the trained model |
| Export | ZIP integrity passed; adapter generation succeeded on one held-out sample |

The run used native `torch_tpu` on PyTorch 2.14.1+cpu, Transformers 4.57.6, PEFT 0.17.1 and Accelerate 1.16.0. Earlier XLA attempts failed due to incompatible PJRT/libtpu versions. The successful run used no paid training infrastructure or paid inference APIs. The generated ZIP was downloaded through Colab. Its CRC passed and the adapter SHA-256 was verified locally as `014739d3474d6cf1553e7ecca0471425a7af2d0fcd8e7fe33c78a60a258c80c1`. The extracted artifact is in the Git-ignored `artifacts/agroverse-mistral-tpu-v1` directory.

A live follow-up inference check on 10 held-out synthetic examples produced 9 exact normalized matches out of 10. This small, templated sample is not an independent production quality gate. The notebook and output were saved privately in Colab. Mistral has not been registered as the local ASK default.

The experiment used only synthetic text from `tools/agri_finetune/data/grounded_math_v3`, excluding tool examples. The adapter was not promoted to ASK. Low loss on templated examples cannot establish real-world accuracy, tool use, multilingual quality or general capability. Independent evaluation and agricultural review remain required.

## Reproduce

1. Open `tools/agri_finetune/agroverse_mistral_tpu.ipynb` in [Google Colab](https://colab.research.google.com/).
2. Select Runtime → Change runtime type → TPU v5e-1 if available on the free tier. Availability and duration vary. Do not enable paid compute.
3. Run the installation cell, restart the session, then run the remaining cells in order. The preflight rejects a non-TPU runtime. The public model download requires internet access and substantial temporary disk and memory.
4. Download `agroverse-tpu-adapter.zip` before the session ends. Extract it locally outside Git. The ZIP contains the adapter and tokenizer, and requires the matching base model for inference.
5. Evaluate the candidate against the existing independent quality gates before any ASK integration. Keep the existing approved model and fallback unchanged.

Sources include the [Mistral model card](https://huggingface.co/mistralai/Mistral-7B-v0.3), [PyTorch TPU guidance](https://docs.pytorch.org/get-started/additional-platforms/), and [Colab resource limits](https://research.google.com/colaboratory/intl/en-GB/faq.html). The Mistral model card specifies Apache 2.0. Colab free access is subject to availability and usage limits.

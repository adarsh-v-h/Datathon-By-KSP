class LLMError(Exception):
    """Raised when an LLM call fails or returns an unexpected response."""
    pass



# CONTRACT
# takes:  model_key (str) — environment variable name resolving to model name
# returns: (bool) — True if model is available, False otherwise
# raises:  nothing
async def ping_model(model_key: str) -> bool:
    """Ping the LLM Service directly via Catalyst QuickML."""
    from llm.client_real import ping_model as ping_model_real
    return await ping_model_real(model_key)


async def call_llm(
    model_key: str,
    prompt: str,
    system_prompt: str,
    max_tokens: int = 4000,
    temperature: float = 0.1,
) -> str:
    """Call the LLM Service directly via Catalyst QuickML."""
    from llm.client_real import call_llm as call_llm_real
    return await call_llm_real(
        model_key=model_key,
        prompt=prompt,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        temperature=temperature,
    )


async def call_batch_llm(items: list[dict]) -> list[str]:
    """Call the LLM Service in batch mode directly via Catalyst QuickML."""
    if not items:
        return []
    import asyncio
    from llm.client_real import call_llm as call_llm_real
    tasks = [
        call_llm_real(
            model_key=it["model_key"],
            prompt=it["prompt"],
            system_prompt=it["system_prompt"],
            max_tokens=it.get("max_tokens", 4000),
        )
        for it in items
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    out = []
    for r in results:
        if isinstance(r, str):
            out.append(r)
        else:
            out.append("")
    return out




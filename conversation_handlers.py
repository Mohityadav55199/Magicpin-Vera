"""Optional multi-turn entry point from the challenge brief (section 7.4)."""
from vera.conversation import reply_to


def respond(state: dict, merchant_message: str) -> dict:
    """Return the next move for a conversation: action "send", "wait" or "end".

    `state` is updated in place. Useful keys: initial_body (first message sent), next_step (the artifact
    delivered on a yes), language ("en" or "hi-en"), customer_id (set for customer conversations).
    """
    return reply_to(state, merchant_message)[0]

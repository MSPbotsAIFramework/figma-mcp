"""Per-tool wording for the generated Figma tools: what a change does, whether it can be undone, what a sensitive read returns."""

EFFECTS = {
    "figma_post_file_duplicate": "Creates a new file in the target folder; the source is unchanged. The copy can be deleted in Figma.",
    "figma_post_team": "Creates a new team owned by the calling user. A team can be deleted only in Figma.",
    "figma_post_team_invites": "Sends invitation emails and adds pending invites to the team. Sent emails cannot be recalled; each address succeeds or fails on its own, see `errors`.",
    "figma_post_team_folder": "Creates a new empty folder in the team. It can be deleted in Figma.",
    "figma_post_comment": "Adds a visible comment to the file, authored by the calling user. Can be removed with figma_delete_file_comment.",
    "figma_delete_file_comment": "Permanently deletes the comment (and its replies); it cannot be recovered.",
    "figma_post_comment_reaction": "Adds an emoji reaction by the calling user. Can be removed with figma_delete_comment_reaction.",
    "figma_delete_comment_reaction": "Removes the calling user's reaction; add it again to restore it.",
    "figma_post_webhook": "Creates a webhook that sends file/team events to the given endpoint, and sends a PING to it at once unless status is PAUSED. Can be removed with figma_delete_webhook.",
    "figma_put_webhook": "Overwrites the webhook's settings (endpoint, events, status). The old values are not kept.",
    "figma_delete_webhook": "Permanently deletes the webhook; it cannot be recovered, create a new one instead.",
    "figma_post_variables": "Bulk creates, updates and DELETES variables and variable collections in the file in one request. Deleted variables are not recoverable through the API (use file version history in Figma); a bad request changes nothing.",
    "figma_post_dev_resources": "Adds dev resource links to nodes; some can fail while the call returns 200, see `errors`. Remove with figma_delete_dev_resource.",
    "figma_put_dev_resources": "Overwrites name/url of the listed dev resources; old values are not kept. Some can fail while the call returns 200, see `errors`.",
    "figma_delete_dev_resource": "Permanently deletes the dev resource link; it cannot be recovered, add it again.",
    "figma_get_comments": "Returns comment text and the names and handles of the people who wrote it.",
    "figma_get_me_profile": "Returns the calling user's name, handle and avatar; email and links are withheld.",
    "figma_get_webhooks": "Returns webhook settings, status and ids; endpoint addresses and passcodes are withheld.",
    "figma_get_webhook": "Returns webhook settings, status and ids; endpoint address and passcode are withheld.",
    "figma_get_webhook_requests": "Returns recent delivery records of a webhook; delivery payloads, request bodies and endpoint addresses are withheld.",
    "figma_get_activity_logs": "Returns organization audit events: actor names, targets, actions and IP addresses; emails and links are withheld.",
    "figma_get_developer_logs": "Returns API and MCP request log entries of the organization, including who called what and from which IP address; request bodies and traces are withheld.",
    "figma_get_ai_usage_daily": "Returns per-user daily AI credit usage of the plan; emails are withheld.",
    "figma_get_payments": "Returns a user's plugin/widget/file payment status; personal details are withheld.",
    "figma_get_local_variables": "Returns design variables and their values for the file; secret-looking names are withheld.",
    "figma_get_published_variables": "Returns published design variables of the file; secret-looking names are withheld.",
}
ADDITIVE = {"figma_post_team", "figma_post_team_invites", "figma_post_webhook"}
NOT_IDEMPOTENT = {"figma_post_team", "figma_post_team_invites", "figma_post_webhook"}
PAGING_PARAMS = (("page_size", "after"), ("page_size", "before"), ("limit", "offset"), ("max", "page"), ("size", "page"), ("page_size", "page_number"), ("limit", "page"))

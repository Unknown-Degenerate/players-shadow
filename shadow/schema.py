"""Validate normalized S1 rows without interpreting gameplay."""
from jsonschema import Draft202012Validator

NULL_FIELDS = 'state_ref screen_type canonical_action adapter_action_id action_context intent intent_source successor_id reward terminated content_hash'.split()
PROPERTIES = {k: {'type': 'null'} for k in NULL_FIELDS}
PROPERTIES.update({k: {'type': ['integer','null'], 'minimum': 0} for k in ('frame_ns','press_ns','release_ns','repeat_events')})
PROPERTIES.update({k: {'type': ['number','null']} for k in ('age_ms','duration_ms')})
PROPERTIES.update({k: {'type': ['string','null']} for k in ('frame','raw_key','frame_sha256')})
PROPERTIES.update({k: {'type': 'boolean'} for k in ('eligible_action','eligible_duration','eligible_transition')})
PROPERTIES.update(schema_version={'const':'shadow/2'}, sample_id={'type':'string'}, session_id={'type':'string'}, action_id={'type':'integer','minimum':1}, held_keys={'type':['array','null'],'items':{'type':'string'}}, focus_at_release={'type':['boolean','null']}, quality_flags={'type':'array','items':{'type':'string'}})
SCHEMA={'$schema':'https://json-schema.org/draft/2020-12/schema','type':'object','properties':PROPERTIES,'required':sorted(PROPERTIES),'additionalProperties':False}

def validate_rows(rows):
    validator=Draft202012Validator(SCHEMA)
    for row in rows:
        validator.validate(row)

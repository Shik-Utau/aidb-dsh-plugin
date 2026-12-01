"""Compare scientific records while excluding the private storage namespace."""
def public_record(value):
    """Drop only the retired public namespace field at every record metadata level."""
    if isinstance(value, dict):
        return {key: public_record(item) for key, item in value.items() if key != 'logical_namespace'}
    if isinstance(value, list):
        return [public_record(item) for item in value]
    return value

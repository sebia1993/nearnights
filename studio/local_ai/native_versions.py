"""Read numeric Windows PE version resources from trusted build members only.

A resource is a self-declared observation, not proof of upstream version,
Authenticode, license compliance, or the absence of vulnerabilities.
"""


def _version(ms, ls):
    if any(type(value) is not int or not 0 <= value <= 0xffffffff
           for value in (ms, ls)):
        raise ValueError('Invalid fixed version field')
    if not (ms or ls):
        return None
    return '.'.join(str(value) for value in
                    (ms >> 16, ms & 0xffff, ls >> 16, ls & 0xffff))


def _result(status, file_version=None, product_version=None):
    return {'status': status, 'file_version': file_version,
            'product_version': product_version}


def read_pe_versions(data, parser_module=None):
    """Use the existing pinned build-only pefile dependency; never load DLLs."""
    if parser_module is None:
        import pefile as parser_module
    pe = None
    try:
        pe = parser_module.PE(data=data, fast_load=True)
        pe.parse_data_directories(directories=[
            parser_module.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
        records = set()
        for entry in getattr(pe, 'VS_FIXEDFILEINFO', ()):
            if getattr(entry, 'Signature', None) != 0xFEEF04BD:
                return _result('invalid')
            try:
                records.add((_version(entry.FileVersionMS, entry.FileVersionLS),
                             _version(entry.ProductVersionMS, entry.ProductVersionLS)))
            except (AttributeError, ValueError):
                return _result('invalid')
        if len(records) > 1:
            return _result('conflicting')
        if not records or records == {(None, None)}:
            return _result('missing')
        return _result('observed', *next(iter(records)))
    except parser_module.PEFormatError:
        return _result('unparseable')
    finally:
        if pe is not None:
            pe.close()

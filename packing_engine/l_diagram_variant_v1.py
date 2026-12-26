"""Scoped extractor comparison; only use in a fresh single-thread queue worker."""
from . import l_diagram_seed_v1,l_diagram_seed_v2
from .l_container_search_v1 import run_l_container


def run_variant(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    version=instance.get('l_diagram_version')
    if version not in ('v1','v2'):raise ValueError('Explicit v1 or v2 diagram arm required')
    previous=l_diagram_seed_v1.extract
    try:
        if version=='v2':l_diagram_seed_v1.extract=l_diagram_seed_v2.extract
        result=run_l_container(instance,seed,cpu_seconds,checkpoint_path,progress_callback)
        result['diagram_extractor_arm']=version
        return result
    finally:
        l_diagram_seed_v1.extract=previous

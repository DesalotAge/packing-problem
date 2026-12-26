"""Safe radical-expression refinement of published benchmark displays.

This checks arithmetic of a source expression, not feasibility of its construction.
No eval/sympify is used; grammar accepts only rational arithmetic and square roots.
"""
import hashlib,json,re
from fractions import Fraction
from pathlib import Path
from .verify import _Interval, _isqrt_interval

class RadicalParser:
    def __init__(self,text):
        self.text=text.replace('–','-').replace('−','-').replace(' ','')
        self.tokens=re.findall(r'\d+(?:\.\d+)?|[()+*/√-]',self.text)
        if ''.join(self.tokens)!=self.text:raise ValueError('unsupported source expression')
        self.i=0
    def peek(self):return self.tokens[self.i] if self.i<len(self.tokens) else None
    def take(self):
        t=self.peek();self.i+=1;return t
    def atom(self):
        token=self.take()
        if token=='-':return -self.atom()
        if token=='√':return _isqrt_interval(self.atom(),digits=60)
        if token=='(':
            z=self.expr()
            if self.take()!=')':raise ValueError('missing closing bracket')
            return z
        if token is not None and re.fullmatch(r'\d+(?:\.\d+)?',token):return _Interval(Fraction(token))
        raise ValueError('unexpected token '+str(token))
    def term(self):
        x=self.atom()
        while True:
            token=self.peek()
            if token in ['*','/']:
                self.take();y=self.atom();x=x*y if token=='*' else x/y
            elif token is not None and (token in ['(','√'] or token[0].isdigit()):x=x*self.atom()
            else:return x
    def expr(self):
        x=self.term()
        while self.peek() in ['+','-']:
            op=self.take();y=self.term();x=x+y if op=='+' else x-y
        return x
    def parse(self):
        z=self.expr()
        if self.peek() is not None:raise ValueError('unconsumed expression')
        return z

def build(root='.'):
    root=Path(root);catalog=root/'catalog/frozen_instances.jsonl'
    if not catalog.exists():catalog=root/'catalog/instances.jsonl'
    instances=[json.loads(x) for x in catalog.read_text().splitlines()]
    snapshots=json.loads((root/'catalog/source_snapshots.json').read_text())['sources'];sources={s['url']:s for s in snapshots};overrides=[];skipped=[]
    for x in instances:
        original=x['benchmark'].get('printed_expression','')
        if original.count('=')<2:continue
        expression=original.split('=')[1].strip()
        try:enclosure=RadicalParser(expression).parse()
        except ValueError as e:skipped.append({'id':x['id'],'expression':expression,'reason':str(e)});continue
        previous=x['benchmark']['interval']
        if enclosure.lo<Fraction(previous['lower']) or enclosure.hi>Fraction(previous['upper']):
            raise ValueError('source exact expression outside displayed interval: '+x['id'])
        src=sources[x['benchmark']['source_url']]
        overrides.append({'id':x['id'],'objective':x['objective'],'normalization':x['normalization'],'exact_expression':expression,'original_source_text':original,
            'benchmark_interval':{'lower':str(enclosure.lo),'upper':str(enclosure.hi)},'original_interval':previous,'source_url':src['url'],'source_snapshot':src['path'],'source_sha256':src['sha256'],
            'evidence_kind':'arithmetic enclosure of source-reported exact bound; source construction not independently verified',
            'arithmetic_proof':'Recursive rational interval +,-,*,/; sqrt bracketed by exact integer square roots at denominator 10^60; see packing_engine.verify._isqrt_interval.'})
    result={'frozen_catalog_sha256':hashlib.sha256(catalog.read_bytes()).hexdigest(),'overrides':overrides,'skipped':skipped}
    (root/'catalog/exact_bound_overrides.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
if __name__=='__main__':
    r=build();print(len(r['overrides']),'overrides,',len(r['skipped']),'unsupported expressions')

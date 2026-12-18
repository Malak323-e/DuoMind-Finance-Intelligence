import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {aggregate, filterRuns, median, pilotRows, runKey, validateIndex, versions, verdict, withTools} from '../lib/evaluation.ts';

const read = name => JSON.parse(readFileSync(new URL('../public/evaluation/'+name+'.json',import.meta.url)));
const data = read('index');
const originals = ['benchmark-50','benchmark-50-stage54-v2-rescore','benchmark-stage54-v3-pilot','stage54-v4-final/benchmark-50-stage54-v4-final'];

test('public records preserve all registered questions, traces and evidence across protocols',()=>{
  assert.equal(validateIndex(data),data);
  for(const version of versions){
    const details=read(version);
    const origin=JSON.parse(readFileSync(new URL('../../preuves-etape54/'+originals[Number(version[1])-1]+'.json',import.meta.url)));
    const rows=data.runs[version];
    assert.equal(rows.length,origin.length);
    assert.equal(Object.keys(details).length,origin.length);
    for(const [i,r] of rows.entries()){
      const o=origin[i], d=details[runKey(r)];
      for(const key of ['protocol','case','question','strategy','success','ms','model_calls']) assert.equal(r[key],o[key]);
      assert.equal(d.answer,o.answer);
      assert.equal(d.trace.length,(o.agent_trace??o.trace??[]).length);
      assert.equal(d.research.length,(o.research??[]).length);
      assert.equal(d.facts.length,(o.numeric_observed??[]).length);
      for(const [j,s] of d.sources.entries()) assert.equal(s.excerpt,o.sources[j].excerpt);
    }
  }
});
test('final indicators reconcile with the independently exported metrics CSV',()=>{
  const lines=readFileSync(new URL('../../preuves-etape54/stage54-v4-final/metriques-v4.csv',import.meta.url),'utf8').trim().split(/\r?\n/);
  const numbers=lines.at(-1).split(',');
  const metric=Object.fromEntries(lines[0].split(',').map((k,i)=>[k,Number(numbers[i])]));
  const a=aggregate(data.runs.v4);
  for (const [field,csv] of Object.entries({success:'success',count:'runs',scored:'assessed',total:'numeric_total',values:'numeric_hits',provenance:'provenance',authentic:'displayed_valid',citations:'citations',calls:'model_calls',revisions:'revisions',fallbacks:'fallbacks'}))
    assert.equal(a[field],metric[csv]);
  assert.equal(a.unscored,data.runs.v4.filter(r=>r.strategy==='llm_only').length);
  assert.equal(a.questions,new Set(data.runs.v1.map(r=>r.case)).size);
});
test('outcomes distinguish unscored, fallback, partial and corrected',()=>{
  const edited=structuredClone(data);
  const row=edited.runs.v3.find(r=>r.fallback);
  row.success=true;
  assert.equal(verdict(row),'fallback');
  assert.equal(aggregate([row]).success,0);
  assert.throws(()=>validateIndex(edited));
  assert.equal(aggregate(data.runs.v4.filter(r=>r.strategy==='llm_only')).rate,null);
  assert.equal(aggregate(data.runs.v1).authentic,null);
  assert.equal(aggregate(data.runs.v1.filter(withTools)).corrections,
    filterRuns(data.runs.v1,'','','corrected').length);
});
test('Wells Fargo filters, historical controls and unseen pilot are isolated',()=>{
  const a=filterRuns(data.runs.v4,'q26 WFC','tools_once','pass');
  assert.equal(a.length,1);
  assert.equal(filterRuns(data.runs.v2,'Q26','tools_once','fallback').length,1);
  assert.equal(pilotRows(data).length,data.pilot.length);
  assert.ok(pilotRows(data).every(r=>!data.runs.v1.some(v=>v.question===r.question)));
  assert.ok(pilotRows(data).filter(r=>r.case==='N5').every(r=>!r.success && r.fallback));
  assert.equal(filterRuns(data.runs.v3,'nonexistent','','').length,0);
});
test('aggregates respond to source changes and do not impute missing medians',()=>{
  assert.equal(median([]),null);
  assert.equal(median([1,4,5,2]),3);
  const rows=structuredClone(data.runs.v4);
  rows[0].success=false;
  assert.equal(aggregate(rows).success,aggregate(data.runs.v4).success-1);
  const bad=structuredClone(data);
  bad.runs.v4.pop();
  assert.throws(()=>validateIndex(bad));
});

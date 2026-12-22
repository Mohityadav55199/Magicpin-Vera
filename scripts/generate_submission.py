"""Generate the 30 canonical baseline outputs offline using the supplied data generator."""
import json
import random
from pathlib import Path
from dataset.generate_dataset import load_seeds, expand_merchants, expand_customers, expand_triggers, SEED
from vera.planner import plan_message


def main():
    root=Path(__file__).resolve().parents[1]
    cats,ms,cs,ts=load_seeds(root/"dataset"); rng=random.Random(SEED)
    m=expand_merchants(ms,rng); c=expand_customers(cs,m,rng); t=expand_triggers(ts,m,c,rng)
    mm={x["merchant_id"]:x for x in m}; cm={x["customer_id"]:x for x in c}
    grouped={}
    for x in t: grouped.setdefault(x["kind"],[]).append(x)
    chosen=[x for k in sorted(grouped) for x in grouped[k][:2]][:30]
    count=0
    with (root/"submission.jsonl").open("w",encoding="utf-8") as f:
        for idx,x in enumerate(chosen,1):
            merchant=mm[x["merchant_id"]]; plan=plan_message(cats[merchant["category_slug"]],merchant,x,cm.get(x.get("customer_id")))
            count+=bool(plan.drafts)
            f.write(json.dumps({"test_id":f"T{idx:02d}",**plan.output()},ensure_ascii=False)+"\n")
    print(f"Generated {len(chosen)} canonical records: {count} sendable, {len(chosen)-count} safely suppressed. Offline baseline; not a judged score.")


if __name__=="__main__":main()

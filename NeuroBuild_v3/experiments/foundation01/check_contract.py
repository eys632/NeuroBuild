"""Verify the direct input contract and study 18 counters. Never call a design model."""
from pathlib import Path
import json
import os

root=Path(__file__).resolve().parents[2]
lab=root/"runtime/foundations/01/checks"
lab.mkdir(parents=True, exist_ok=True)
os.environ["NEUROBUILD_RUNTIME_DIR"]=str(lab/"non_cad")
from backend.bim import ChangeRequest
from pydantic import ValidationError


def main():
    mapping=ChangeRequest.model_json_schema()["properties"]["command"]["discriminator"]["mapping"]
    assert set(mapping)=={"create_layout","move","add_exterior_windows"}
    rejected=[]
    for value in [dict(type="resize_wall",object_id="W",length=10),
                  dict(type="move",object_id="W",dx=0,dy=0,length=10),
                  dict(type="add_exterior_windows",center_rule="midpoint")]:
        try:
            ChangeRequest.model_validate(dict(base_revision=1, command=value))
        except ValidationError as exc:
            rejected.append([value["type"],exc.errors()[0]["type"]])
    assert len(rejected)==3
    prior=root/"runtime/generalization/experiment18/summary"
    public=json.loads((prior/"counts.json").read_bytes())["main"]["all/T"]
    result=dict(command_types=list(mapping),unsupported=rejected,
                study18={k:public[k] for k in ("total","proposed","used","accepted")})
    assert result["study18"]==dict(total=47,proposed=1,used=0,accepted=0)
    path=lab/"direct.json"
    if path.exists():
        assert json.loads(path.read_bytes())==result
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(result,f,indent=2)
    print(result)


if __name__=="__main__":
    main()

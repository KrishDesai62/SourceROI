"""Measurement validity: nonadditive removals, missing labels and leakage boundaries."""
import pytest
from tools.benchmark_empirical import availability_ablation, confusion, loss, strong_select


def test_joint_removal_cannot_be_inferred_from_individual_coverage():
    side={'chunks':[{'id':'d#0','document_id':'d','source_id':'s','text':'protected quote'},
                    {'id':'d#1','document_id':'d','source_id':'s','text':'protected quote'}]}
    tasks=[{'id':'t','evidence':[{'document_id':'d','quote':'protected quote'}]}]
    result, retained=availability_ablation(side,tasks,'passage')
    assert result['individual_potentially_redundant']==2
    assert result['joint_lost_tasks']==['t']
    assert not result['joint_preserves_all'] and retained==[]


def test_relative_loss_does_not_hide_preexisting_failure_or_unknown():
    before=[{'task_id':'partial','reference_coverage':.5},{'task_id':'unknown','reference_coverage':None}]
    assert loss(before,[{'task_id':'partial','reference_coverage':.25},{'task_id':'unknown','reference_coverage':None}])==['partial']
    assert loss(before,before)==[]


def test_empty_positive_denominators_are_unknown():
    assert confusion([],[],['a'])=={'tp':0,'fp':0,'fn':0,'tn':1,'precision':None,'recall':None,'f1':None}
    with pytest.raises(AssertionError):confusion(['unregistered'],[],['a'])


def test_conventional_targeting_gets_lexical_and_unknown_dependencies():
    tasks=[{'id':'direct','question':'unrelated words','evidence':[{'document_id':'d'}]},
           {'id':'lexical','question':'business mileage rate','evidence':[{'document_id':'other'}]},
           {'id':'unknown','question':'what?','evidence':[]},
           {'id':'unrelated','question':'lunar insurance','evidence':[{'document_id':'other'}]}]
    spec={'changes':[{'document_id':'d','removed_passages':['business mileage 67'],'added_passages':[]}]}
    assert strong_select(tasks,spec)==['direct','lexical','unknown']

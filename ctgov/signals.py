"""What the registry's own stop-reason text says, read by fixed rules (mapper 0.3).

The stop-reason classifier is not trusted on its own to decide that a trial counts against its
claim: on the full run it never gave Success, Endpoint Met or Interim Analysis, so trials stopped
because the treatment worked were classed Negative. These rules are a second, independent reader.
They only ever hold a trial for a person; they never make a record count against its claim.

  success_statement(text)   the text says the treatment worked or the endpoint was met
  failure_statement(text)   the text says the treatment failed, or caused harm
  outside_evidence(text)    the text rests on evidence from outside this trial
  control_arm(text)         the text puts the failure or harm in the control arm
  too_few(text, failure)    the failure may come from too few events or participants
  running_futility(text)    "futility" is about recruiting or running the trial, not the treatment (mapper 0.7)
  futility_unclear(text)    futility given beside recruitment or feasibility, with no failure of the treatment stated
  no_assessment(text)       the trial could not assess the effect at all (mapper 0.7)
  harm_doubted(text)        the sponsor doubts the harm it stopped for (mapper 0.7)
  clean(text)               the registry's markdown and HTML escapes removed
"""
from __future__ import annotations

import html
import re

# ----- the registry's formatting escapes (fix 7) -----
# ClinicalTrials.gov API v2 returns text as markdown, so "[PI]" arrives as "\[PI\]" and "&" as "\&".
_MD_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")


def clean(text: str | None) -> str | None:
    """The text as the registry displays it: markdown backslash escapes and HTML entities removed."""
    if text is None:
        return None
    t = str(text)
    # An entity escaped more than once, in any case, is undone in full (mapper 0.6: NCT06561425 lists
    # "Lymphomas Non-Hodgkin&Amp;Amp;#39;s B-Cell", which read into the sentence as it stood).
    for _ in range(4):
        u = html.unescape(re.sub(r"&amp;", "&", t, flags=re.I))
        if u == t:
            break
        t = u
    return _MD_ESCAPE.sub(r"\1", t)


# ----- success (fix 1) -----
_SUCCESS = re.compile(
    r"(stopped|halted|terminated|ended|closed|discontinued|discontinuation|interrupted)"
    r"[^.;]{0,40}?\b(for|due to|because of) (overwhelming |early |clear |positive |proven )?(efficacy|benefit|success)\b(?!\s*(futility|reasons? only|and safety|or safety|/|-|and risk|or risk|risk))"
    r"|stopping (rule|boundary|boundaries|criteri\w*) for (overwhelming )?(efficacy|benefit)"
    r"|(boundary|criteri\w*|threshold) for (overwhelming )?(efficacy|benefit|superiority) (was |were |had been |has been )?(met|reached|crossed|achieved)"
    r"|criteria for efficacy (were|was) met|(efficacy|benefit) (boundary|criteri\w*) (was |were |had been )?(met|reached|crossed)"
    r"|(met|reached|achieved|having met|meeting) (its|the|their|all) (pre-?specified |pre-?defined )?(co-?)?primary (efficacy )?(end ?points?|objectives?|outcomes?)"
    r"|primary (efficacy )?(end ?points?|objectives?|outcomes?|outcome measure) (was |were |had been |has been |have been )?(met|reached|achieved|significant|attained)"
    r"|(efficacy )?end ?points? (was |were |had been |has been )?(met|reached|achieved)\b"
    r"|\bpositive (interim|results?|outcomes?|efficacy|findings?|data|trial|study|readout)"
    r"|(showed|shown|show|shows|demonstrated|demonstrating|detected|observed|produced|revealed|indicated|confirmed|achieved|yielded|found)"
    r"[^.;]{0,30}?\b(statistically )?(significant|substantial|overwhelming|clear|marked|meaningful|striking)(ly)? "
    r"(benefit|efficacy|improvement|reduction|results?|superiority|effect|advantage|difference in favou?r)"
    r"|\b(statistically )?significant (benefit|efficacy|improvement|results?|superiority|advantage|reduction)\b(?! (was|were) not)"
    r"|overwhelming (benefit|efficacy|superiority|evidence of (benefit|efficacy))"
    r"|(efficacy|benefit|superiority) (was |has been |had been |were |is )?(clearly )?(demonstrated|established|proven|confirmed|shown|observed)"
    r"|(demonstrated|proven|established|showed|shown) (the )?(efficacy|benefit|superiority)"
    r"|superiority of (the )?(experimental|investigational|intervention|treatment|study|active|new)"
    r"|(was|is|proved|proven) (clearly |significantly )?(superior|effective|efficacious)\b"
    r"|(higher|better|greater) than (expected|anticipated)[^.;]{0,30}?(cure|response|efficacy|benefit|success)"
    r"|(rate of cure|cure rate)[^.;]{0,30}?(higher|better|greater) than"
    r"|(reached|met) the end ?point (quicker|faster|sooner|earlier)"
    r"|objectives? (of the study )?(were|was|have been|had been) (met|achieved|satisfied|reached)"
    r"|\b(study|trial|treatment|therapy|intervention|end ?points?|objectives?) (was |were |has been |have been |proved |proven )?(a |an )?(clear |early )?success(ful)?\b"
    r"|\bsuccessfully (met|meeting|achieved|achieving|reached|reaching|demonstrated|showed|concluded with)\b(?! (recruitment|enrolment|enrollment))"
    r"|\bearly success\b"
    r"|\b(significant(ly)? )?beneficial (effect|effects|outcome|outcomes|response)\b"
    r"|\b(activity|efficacy|response) signal (had been |has been |was |were )?(observed|seen|detected|identified)"
    r"|\bnon-?inferiority( (criterion|criteria|margin|boundary|hypothesis|end ?point|objective|goal))? (was |were |has been |had been )?(met|reached|demonstrated|established|shown|achieved|confirmed|proven)"
    r"|\b(confidence interval|CI)[^.;]{0,15}\bfor non-?inferiority (was |were )?(met|reached|achieved)"
    r"|\b(demonstrated|established|showed|shown|confirmed|proved|met) (the )?non-?inferiority"
    r"|\b(showed|shown|show|shows|demonstrated|revealed|indicated|confirmed) (a |the )?(clear |significant |statistical )?superiority\b"
    r"|(identified|achieved|reached|observed|demonstrated|showed|shown|found)[^.;]{0,20}\bclinically meaningful\b[^.;]{0,40}\b(reduction|improvement|benefit|effect|response|change)"
    r"|\b(study|trial|primary) (goal|aim|objective)s? (was |were |has been |had been )?(reached|achieved|met|attained)|\(study goal\)",
    re.I,
)
# A success phrase is not read as success when a negation sits just before it in the same clause.
_NEGATED_BEFORE = re.compile(
    r"\b(no|not|non|never|nor|neither|without|lack|lacked|lacking|failed|fail|fails|failure|"
    r"futil\w*|unlikely|insufficient|did not|didn't|does not|doesn't|would not|wouldn't|could not|"
    r"couldn't|cannot|can't|will not|won't|unable|chance|probability|likelihood|likely|absence|"
    r"less|questioned|question|doubt|whether|if|limited|minimal|little|modest|marginal|insufficient|"
    r"poor|weak|small|hoped|hope|expected|anticipated|potential|possible|aim|aimed|goal|designed)\b[^.;:]{0,100}$",
    re.I,
)
_NEGATED_AFTER = re.compile(
    r"^[^.;:]{0,25}\b(not|was not|were not|could not|did not|futility|unlikely|less than|below|lower than)\b"
    r"|^[^.;:]{0,60}\bin favou?r of (the )?(control|placebo|comparator|standard|usual|sham|reference)", re.I)
_NEGATION_INSIDE = re.compile(r"\b(no|not|non(?!-?inferior)|never|without|lack|failed|futil\w*|unlikely|insufficient|limited)\b", re.I)


def _unnegated(pattern: re.Pattern, text: str) -> list[str]:
    hits = []
    for m in pattern.finditer(text):
        before = text[max(0, m.start() - 60): m.start()]
        after = text[m.end(): m.end() + 70]
        if not _NEGATED_BEFORE.search(before) and not _NEGATED_AFTER.search(after) \
                and not _NEGATION_INSIDE.search(m.group(0)):
            hits.append(m.group(0))
    return hits


def success_statement(text: str) -> str | None:
    """The first phrase saying the treatment worked, or None."""
    hits = _unnegated(_SUCCESS, text or "")
    return hits[0] if hits else None


# ----- failure or harm (fixes 2 and 3) -----
# Phrases that mention safety or efficacy only to rule them out are removed before looking.
_HARM_WORD = (r"(safety|tolerability|toxicity|toxicities|dose[- ]limiting toxicit\w*|DLTs?|adverse (events?|reactions?|effects?)|"
              r"side[- ]effects?|SAEs?|AEs?|deaths?|(grade|gr\.?)\s*\d(/\d)?\s*(AEs?|adverse events?|toxicit\w*))")
# one "no" can cover a list: "no DLTs, no related deaths, SAEs or Gr. 3/4 AEs"
_HARM_LIST = (_HARM_WORD + r"((\s*,\s*|\s+or\s+|\s+and\s+|\s*/\s*|\s*&\s*)(no\s+)?(related\s+|serious\s+|treatment[- ]related\s+|drug[- ]related\s+)?"
              + _HARM_WORD + r")*")
_RULED_OUT = re.compile(
    # "no safety concerns", "no evidence of safety concerns", "No dose-limiting toxicity was observed",
    # "had no concerns with safety", "no safety or efficacy signals"
    r"\b(no|without|absence of|nor|neither|not any)\s+([\w-]+\s+){0,3}?" + _HARM_LIST +
    r"( (or|and|nor|&) (safety|efficacy|tolerability|toxicity|integrity))?"
    r"((\s+(?!(and|or|but|no|nor)\b)[\w-]+){0,2}\s+(concerns?|issues?|signals?|findings?|problems?|risks?|events?|reasons?|observed|seen|identified|noted|reported|occurred))?"
    # "did not demonstrate any safety concerns"
    r"|\b(did|does|do|has|have|had) not (show|demonstrate|reveal|raise|identify|indicate|find|detect)\s+(any )?(new |unexpected |significant )?" + _HARM_WORD + r"(\s+(concerns?|issues?|signals?|problems?|findings?))?"
    # "was not terminated for safety reasons", "not stopped due to safety concerns", "not due to patient safety"
    r"|\bnot\b(\s+[\w-]+){0,3}?\s+(due to|for|because of|related to|based on|driven by|linked to|a result of|attributable to|associated with)\s+([\w-]+\s+){0,2}" + _HARM_WORD +
    r"\b(?:(?!\b(but|because|due to|since|rather|instead)\b)[^.;])*"
    # "not due to safety ...", "non-safety reasons", "not related to safety concerns or lack of efficacy":
    # set aside up to the next "but", full stop or semicolon, so "not due to safety but lack of efficacy" still counts
    r"|\b(not|non)[- ]?\s*((related|due|because|based|driven|linked|attributable|connected)( to| of| on| by| with)?|for|as a result of)?"
    r"\s*(any |the |new |a |an )?(safety|toxicity|tolerability|efficacy)\b(?:(?!\b(but|because|due to|since|rather|instead)\b)[^.;])*"
    r"|\bunrelated to\s+(\w+ ){0,2}(safety|efficacy|toxicity)\b(?:(?!\b(but|because|due to|since|rather|instead)\b)[^.;])*"
    # "an interim analysis to rule out futility was positive", "futility criteria were not met"
    r"|\b(rule|ruled|ruling) out futility\b[^.;]*|\bfutility (boundary |criteri\w* |threshold |analysis )?(was |were )?(not (met|reached|crossed)|ruled out|excluded)\b"
    # "a serious adverse event that is unrelated to the study drug"
    r"|\b(serious )?(adverse (events?|reactions?)|SAEs?|AEs?)\b[^.;]{0,40}\b(unrelated|not related|not attributable|not considered related)\b[^.;]*",
    re.I,
)
_W = r"(?:[\w-]+ ){0,3}"  # up to three words in between, e.g. "lack of improved clinical efficacy"
_EFFECT = r"(efficacy|benefit|benefits|effect|effects|effectiveness|response|responses|activity|improvement|advantage|signal|difference|superiority|impact|efficacious)"
_FAILURE = re.compile(
    r"futil\w*"
    r"|\black(ed|ing|s)? (of|in) " + _W + _EFFECT +
    r"|\b(no|without|absence of|absent) " + _W + _EFFECT +
    r"(?!\s+(analysis|analyses|assessment|evaluation|data|review|measurements?|endpoints? (was|were) (assessed|analy[sz]ed))\b)" +
    r"|\binsufficient (?!(data|information|numbers?|power|follow-?up)\b)" + _W + r"(efficacy|effectiveness|benefit|activity|response|improvement|evidence)"
    r"|\b(discouraging|disappointing|unpromising|unsatisfactory|nonsatisfactory|non-satisfactory|suboptimal|sub-optimal|underwhelming|lackluster|lacklustre|unconvincing) "
    r"|\bnot (promising|encouraging|satisfactory|convincing|obvious|attainable|achievable|feasible to (show|demonstrate))"
    r"|\b(less|lower|smaller|weaker) than (expected|anticipated|hoped|predicted)"
    r"|\b(did|does|do|would|could|will|was|were|is|has|have|had) not (\w+ )?(meet|reach|show|demonstrate|achieve|reduce|improve|confirm|support|provide|translate|result|produce|lead|offer|prove|attain|separate|differ|work|yield|warrant|justify|be met|been met|met|reached|shown|demonstrated|achieved)"
    r"|\bmiss(ed|es|ing)? (\w+ )?(its |the |their |a )?(primary |co-?primary |main )?(efficacy )?(end ?points?|objectives?|targets?|outcomes?)"
    r"|\b(efficacy|safety|tolerability|toxicity|liver|cardiac|cardiovascular|renal|hepatic) (concerns?|issues?|problems?|signals?|findings?|risks?)\b"
    r"|\b(concerns?|worries|worry) (about|over|regarding|on|for|with) (the |potential |possible )?(\w+ )?(safety|efficacy|toxicity|tolerability|risks?)"
    r"|\b(patient|participant|subject)s?'? safety\b|\bsafety (of|for) (the )?(patients|participants|subjects)\b|\bfor safety reasons?\b|\bdue to safety\b|^\s*safety\s*\.?\s*$"
    r"|\b(increased|higher|excess|elevated|unexpected|greater) (\w+ ){0,2}(risks?|rates?|incidence|numbers?|frequency|occurrence|mortality|deaths?|events?)\b"
    r"|\b(convulsions?|seizures?|GVHD|graft[- ]versus[- ]host|passed away|hospitali[sz]ations?|arrhythmi\w*|tachycardia|QTc?|cancer events|tumou?r (growth|progression))\b"
    r"|\bpoorly tol\w*|\bnot (well )?tolerat\w*|\b(intolerable|untolerable|not tolerable)\b"
    r"|\b(low|small|limited|poor) (probability|likelihood|chance) (that|of)\b"
    r"|\b(did|does|do) not (believe|expect|anticipate|think)\b[^.;]{0,60}\b(would|could|will|can) (be met|be reached|be achieved|succeed|meet|reach|show)"
    r"|\black(ed|ing|s)? (of |in )?(sufficient |adequate |clinical |significant |meaningful |statistical |substantive |robust |convincing |any |demonstrable |proven |expected |anticipated |a |an )*"
    r"(efficacy|benefit|effect|effects|effectiveness|response|responses|activity|improvement|advantage|signal|difference|superiority)"
    r"|\bno (clinical(ly)? |statistical(ly)? |significant |additional |survival |meaningful |apparent |substantive |further |relevant |clear |obvious |measurable |detectable |sufficient |therapeutic |treatment |positive |real |overall |objective |convincing |evidence of |signs? of |indication of )*"
    r"(benefit|effect|effects|efficacy|difference|improvement|response|responses|activity|advantage|signal|superiority|impact)"
    r"|\bnot (sufficiently |significantly |adequately |clinically |more )?(effective|efficacious|superior|beneficial|active|better)"
    r"|(did|does|do|would|could|will|was|were|is|has|have|had) not (meet|reach|show|demonstrate|achieve|reduce|improve|confirm|support|provide|translate|result|produce|lead|offer|prove|attain|separate|differ|work|be met|been met|met|reached|shown|demonstrated|likely)"
    r"|(failed|fail|fails|failure|unable) to (meet|reach|show|demonstrate|achieve|reduce|improve|confirm|detect|prove|replicate|separate|attain)"
    r"|\bmiss(ed|es|ing)? (its|the|their|a) (primary )?(end ?point|objective|target)"
    r"|unlikely to (meet|reach|show|demonstrate|achieve|succeed|be (successful|positive|effective))"
    r"|(low|small|insufficient|limited) (probability|likelihood|chance) of (success|meeting|reaching|showing|demonstrating|a positive)"
    r"|\b(insufficient|inadequate|minimal|poor|low|limited|modest|marginal|disappointing|negative|unfavou?rable|weak|reduced|lower than expected) "
    r"(clinical |therapeutic |treatment |anti-?tumou?r |preliminary |interim )?(efficacy|benefit|activity|response|responses|effect|results?|outcomes?|findings?|data|trend|signal)"
    r"|\b(ineffective|inefficac\w*|non-?efficac\w*|ineffectiveness)\b"
    r"|\bnegative (study|trial|results?|outcomes?|findings?|data|trend|interim)"
    r"|(?<!non-)(?<!non)(?<!non )\b(inferior|inferiority)\b|\bnot non-?inferior|\b(worse|worsening|detrimental)\b"
    r"|in favou?r of (the )?(control|placebo|comparator|standard|usual|sham)"
    r"|\b(toxicit\w*|toxic|hepatotox\w*|cardiotox\w*|nephrotox\w*|neurotox\w*)\b"
    r"|\b(adverse|serious) (events?|reactions?|effects?|outcomes?)\b|\b(SAEs?|AEs?|SUSARs?)\b"
    r"|\bsafety (concerns?|issues?|signals?|reasons?|findings?|problems?|risks?|events?)\b"
    r"|\b(deaths?|died|fatal\w*|mortality|life-threatening)\b"
    r"|\bside[- ]effects?\b|\b(intoleran\w*|poorly tolerated|not tolerated|tolerability (issues?|concerns?|problems?))\b"
    r"|\bdose[- ]limiting\b|\b(harm|harmful|unsafe|unacceptable)\b"
    r"|\b(unfavou?rable|negative|poor|inadequate|insufficient) (overall )?(risk[- /]benefit|benefit[- /]risk)"
    r"|\b(risk[- /]benefit|benefit[- /]risk) (profile |ratio |balance |assessment )?(was |is |were |became )?(not |no longer )?(un(favou?rable|acceptable)|negative|insufficient)"
    r"|\b(risk[- /]benefit|benefit[- /]risk) (profile |ratio |balance )?(was |is )?(not|no longer) (favou?rable|acceptable|positive|sufficient)"
    r"|\b(increased|higher|excess|elevated|unexpected) (rate|incidence|number|risk|frequency|occurrence)s? of\b"
    r"|\b(complications?|infections?|bleeding|haemorrhage|hemorrhage|rejection)\b"
    r"|\b(thrombosis|thrombotic|thromboembol\w*|thrombus|thrombi|thrombocytopenia|embolism|embolic|emboli|DVT|VTE)\b"
    r"|\brelapse rates?\b|\b(high|higher|increased|excess\w*|unexpected\w*|early|frequent) (\w+ ){0,2}relapses?\b"
    r"|\b(high|higher|increased|rapid|early|excess\w*|unexpected\w*) (rate of |rates of |incidence of )?(disease |tumou?r )?progression\b"
    r"|(?<!until )\b(disease|tumou?r) progression\b|\bprogressive disease\b|\bprogressed on\b"
    r"|\b(halting|stopping) (rules?|criteri\w*) \((safety|toxicity)\)|\b(safety|toxicity|tolerability) (halting |stopping )(rules?|criteri\w*)"
    # mapper 0.11 (round-2 audit, NCT00580151 "Closed due to no response from PI to IRB"): a person not answering is no failure
    r"|too (small|low|few responses)|did not respond(?! to (the )?(sponsor|IRB|investigator|PI|site|request|queries|e-?mails?|letters?|calls?))"
    r"|non-?respon\w*(?! (from|by) (the )?(PI|investigators?|sponsors?|sites?|IRB|ethics|staff|centers?|centres?))"
    r"|\bno (objective |partial |complete )?respon(?!\w*\s+(from|by|to|of) (the )?(PI|principal investigator|investigators?|sponsors?|sites?|IRB|ethics|committee|FDA|agency|staff|centers?|centres?|request|queries|e-?mails?|letters?|calls?)\b)",
    re.I,
)


_NOT_A_FINDING = re.compile(
    r"\b(data (and|&) )?safety (and efficacy )?(monitoring|review) (board|committee|group|panel)s?\b|\bDSMBs?\b|\bDMCs?\b|\bIDMCs?\b"
    r"|\b(to assess|to review|reviewed for|review of|evaluation of|assessment of|analysis of|evaluable for|data on) (the )?(safety|efficacy)( and (safety|efficacy|tolerability))?( data)?\b"
    r"|\bsafety (run-?in|lead-?in|cohort|review|analysis|evaluation|follow-?up|population)\b"
    r"|\b(safety|efficacy) (and|or) (pharmacokinetics?|PK|tolerability) (have been|were|was) (characterized|assessed|evaluated)",
    re.I,
)


def harm_denied(text: str) -> str | None:
    """The first phrase in which the text denies harm ("no safety issues arose"), or None."""
    m = _RULED_OUT.search(text or "")
    return m.group(0) if m and re.search(_HARM_WORD, m.group(0), re.I) else None


# mapper 0.11: a person or office not answering ("no response from PI to IRB", NCT00580151) is not a treatment response
_NO_REPLY = re.compile(r"\b(no|lack of|without|absence of) (\w+ )?(responses?|reply|replies|answers?)\s+(from|by|of|to) (the )?(PI|principal investigators?|"
                       r"investigators?|sponsors?|sites?|IRB|ethics|committees?|FDA|agency|staff|centers?|centres?|requests?|queries|e-?mails?|letters?|calls?)\b", re.I)


def failure_statement(text: str) -> str | None:
    """The first phrase saying the treatment failed or caused harm, or None."""
    t = _NOT_A_FINDING.sub(" ", _RULED_OUT.sub(" ", _NO_REPLY.sub(" ", text or "")))
    m = _FAILURE.search(t)
    return m.group(0) if m else None


# ----- harm or failure reported in the control arm, not the treatment arm (fix 2) -----
_CONTROL_ARM = re.compile(
    r"(?<!than )(?<!versus )(?<!vs\. )(?<!vs )\bin (the )?(active |placebo |standard |usual[- ]care |sham |reference )?(comparator|control|placebo|standard[- ]of[- ]care|SOC|reference|usual[- ]care) (arm|group|cohort)s?\b"
    # mapper 0.8: NCT01342016 "Due to safety concern of active control drug" counted against tacrolimus
    r"|\b(of|with|from|about|on) (the )?(active[- ])?(control|comparator|reference) (drug|medication|medicine|product|treatment|therapy)\b"
    # round 4 (L-ctgov-41): NCT00387348 "DSMB stopped study because placebo arm had more adverse events"
    r"|\b(the )?(placebo|control|comparator|sham) (arm|group)s? (had|showed|experienced|reported)\b",
    re.I,
)


def control_arm(text: str) -> str | None:
    """The phrase placing the failure or harm in the control arm, or None."""
    m = _CONTROL_ARM.search(text or "")
    return m.group(0) if m else None


# ----- evidence from outside this trial (fix 4) -----
_OUTSIDE = re.compile(
    r"\b(pre-?clinical|non-?clinical|animal|animals|monkeys?|primates?|non-?human|rats?|mice|mouse|"
    r"dogs?|rodents?|in vitro|toxicology (study|studies|findings?|data))\b"
    r"|\b(another|other|separate|parallel|sister|companion|related|parent|similar|larger|earlier|previous|prior|pivotal|ongoing|confirmatory|different|independent|associated) "
    r"(phase \w+ )?(studies|study|trials?|programs?|programmes?|cohorts?)\b"
    r"|\bphase (i{1,3}|iv|[1-4][ab]?)(/(i{1,3}|[1-4]))? (studies|study|trials|trial)\b(?!\s*(was |has been |is )?(halted|terminated|stopped|closed|discontinued|ended))"
    r"|\b(results?|data|findings?) (from|of|in) (the |a |an )?(?-i:[A-Z0-9][A-Z0-9-]{2,})\b[^.;]{0,20}(study|studies|trial|trials|program|programme)\b"
    r"|\bin (the |a )?(?-i:[A-Z][A-Z0-9-]{2,}) (study|trial|program|programme)\b"
    r"|(?-i:\b[A-Z][A-Za-z]*\d*-[A-Z0-9-]*\d[A-Z0-9-]*\b)[^.;]{0,25}\b(study|trial)\b"
    r"|\bNCT ?\d{8}\b|\b(core|main|extension|feeder|lead(-?in)?|base) (study|trial)\b"
    r"|\b(in|from|of|with) (?-i:[A-Z][A-Z0-9]*-[A-Z0-9-]*\d[A-Z0-9-]*)\b"
    r"|\b(results?|outcomes?|data|findings?|failure) (of|from) (the )?(?-i:[A-Z][A-Z0-9-]*\d[A-Z0-9-]*)\b"
    r"|(?-i:\b[A-Z][A-Z0-9-]{3,}\b) (trial|study)('s)? (results?|data|findings?|outcomes?)\b"
    r"|\b(first|second|third|other|another|earlier|previous|initial|parallel|ongoing) phase (i{1,3}|iv|[1-4][ab]?)\b"
    r"|\b(development )?program(me)?s?\b[^.;]{0,50}\b(was |were |has been |had been )?(terminated|discontinued|stopped|halted|ended|closed)\b"
    r"|\b(termination|discontinuation|closure|end) of (the )?(\w+ ){0,3}(development )?program(me)?s?\b"
    r"|\bwithdrawn from the market\b|\bmarket withdrawal\b"
    r"|\b(from|in|across) (\w+ ){0,2}(trials|studies)\b"
    r"|\bclinical development (of |for )?(\S+ ){0,5}(was |has been |had been )?(stopped|discontinued|terminated|halted|ended)"
    r"|\bclinical hold\b|\bpost-?marketing\b|\bin the \w+ (development )?program(me)?\b"
    r"|\b(in|from) (study |trial |protocol )?(?-i:[A-Z]{2,}\d{3,}[A-Z0-9]*)\b(?!\s+(was|is|in|as|at|for|monotherapy|treatment|dose|doses|group|arm|cohort|patients|participants|subjects))"
    r"|\bclass of (drugs?|agents?|compounds?|medications?|medicines?)\b|\bdrug class\b|\b\w+ class (effect|of drug)"
    r"|\b(another|other|separate|parallel|sister|companion|related|parent|similar|larger|earlier|previous|prior|pivotal|independent|associated) (?-i:[A-Z][A-Z0-9-]{3,}) (studies|study|trials?)\b"
    r"|\b(results?|outcomes?|data|findings?) (of|from) (the )?(?-i:\d+[A-Z]+\d+)\b"
    r"|\b(results?|outcomes?|data|findings?) (of|from|in) (the )?(study|trial|protocol) (?-i:[A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*)\b"
    r"|\b(previously|elsewhere|externally) (reported|published|observed|seen)\b"
    r"|\b(published|external|new|emerging|new emerging|newly emerging) (data|literature|evidence|information|results)\b"
    # mapper 0.8: NCT03107052 "terminated after the episodic cluster study was terminated due to a pre specified futility analyses"
    r"|\b(after|because|since|following|as|when|once) (the |a |an )(?!this\b|present\b|current\b)"
    r"((?!the\b|this\b|analysis\b|review\b|interim\b|data\b|DSMB\b|DMC\b|IDMC\b|sponsor\b)[\w-]+ ){1,4}(study|trial)\b (was |were |had been |has been )(terminated|stopped|halted|discontinued|closed)\b"
    r"|\bclass effect\b|\b(FDA|EMA|MHRA|regulatory) (warning|alert|safety communication|communication)\b"
    r"|\bacross (the )?(program|programme|development program)\b|\bprogram-wide\b"
    # mapper 0.7, from the Day 7 review: "another hepatocellular study using OSI906" (NCT01334710), "a study was
    # published during initial recruitment" (NCT03383588), "bibliographic evidence" (NCT02033278), "in dose
    # ranging study" (NCT03170232, a separate study), "all follow up studies were terminated"
    r"|\b(another|separate|sister|companion|parent) ([\w-]+ ){1,3}(study|studies|trials?)\b"
    r"|\b(study|studies|trials?|paper|article|meta-?analys[ie]s|review|report)s? (was |were |has been |had been |have been )?published\b"
    r"|\bpublished (\w+ ){0,2}(study|studies|trials?|paper|meta-?analys[ie]s|review|evidence|data|results)\b"
    r"|\bbibliograph\w*|\b(new|recent|emerging) (\w+ ){0,2}literature\b"
    r"|\bliterature (shows?|showed|suggests?|suggested|indicates?|indicated|reports?|reported)\b|\bevidence (in|from) (the )?literature\b"
    r"|\b(in|from) (a |an |the )?(separate |another |earlier |previous |prior )?dose[- ](ranging|finding) (study|trial)\b"
    # mapper 0.10 (reader audit, 1 Dec 2026): NCT00597649 "The 001 trial did not show benefit versus placebo", another trial
    # named only by its number
    r"|\bthe (?-i:\d{3}) (study|trial)\b"
    # mapper 0.10.1 (read of the 0.10 run): a study code with no hyphen before "study" or "trial" (NCT03642132 "Phase 3 B9991010
    # study was stopped due to futility"); the trial's own code is told apart by the mapper (_outside_phrase)
    r"|(?-i:\b[A-Z]{1,6}\d{4,}[A-Z0-9]*\b)\s+(study|trial)\b(?!\s+(drug|medication|product|treatment|intervention|arm|group))",
    re.I,
)


# ----- a failure that comes from too few events or participants, not from the treatment (fix 2) -----
_FEW_EVENTS = re.compile(
    r"\b(low|lower|reduced|insufficient)( than (expected|anticipated|planned|projected|predicted))? (\w+ ){0,3}(incidence|event rates?|events|number of events)"
    r"|\b(incidence|event rates?|events)( \w+){0,4} (was |were |is )?(lower|fewer|less) than (expected|anticipated|planned|projected|predicted)"
    r"|\bunder-?powered\b|\b(insufficient|inadequate|not enough) (statistical )?power\b"
    r"|\b(insufficient|inadequate|not enough|lack of) (data|information|follow-?up)\b( \w+){0,2} (to|for) (determine|assess|evaluate|judge|conclude|show|demonstrate)"
    r"|\b(increased|larger|bigger|greater) sample size( \w+){0,3} (required|needed|necessary)\b"
    r"|\b(lack of|few|too few|low number of|insufficient number of|small number of) (\w+ ){0,2}events\b"
    r"|\b(mortality|death rate|event rate|incidence|decline|progression rate|disease progression)( \w+){0,4} (was |were |is )?(much |far |considerably )?(lower|smaller|less|slower) than (expected|anticipated|planned|predicted|projected)"
    r"|\b(lower|smaller|slower) than (expected|anticipated) (\w+ ){0,2}(decline|mortality|incidence|event rate|progression)",
    re.I,
)
_FEW_PEOPLE = re.compile(
    r"\b(low|lower|slow|slower|poor|insufficient|inadequate)( than (expected|anticipated|planned|projected))? (\w+ ){0,2}(accrual|enrol+ment|recruitment)",
    re.I,
)
_FUTILE_RECRUITING = re.compile(
    r"\bfutil\w* (of|in|for) (the )?(\w+ )?(enrol\w*|recruit\w*|accrual|feasibility)|\b(enrol\w*|recruit\w*|accrual) futil\w*", re.I)


def too_few(text: str, failure: str | None) -> str | None:
    """A phrase saying the failure may come from too few events or people rather than the treatment, or None.

    Too few events, or too little power, always counts. Too few people counts only when the stated failure
    is futility alone, since "lack of efficacy and slow accrual" still says the treatment did not work."""
    m = _FEW_EVENTS.search(text or "")
    if m:
        return m.group(0)
    m = _FUTILE_RECRUITING.search(text or "")
    if m:  # "futility of enrolment" is about recruiting, not the treatment
        return m.group(0)
    m = _FEW_PEOPLE.search(text or "")
    if m and (failure is None or failure.lower().startswith("futil")):
        return m.group(0)
    return None


# ----- mapper 0.7, from the Day 7 review -----
# Futility about recruiting or running the trial, not the treatment: NCT04892680 and NCT04641975 "operational
# futility", NCT04141917 "Operational futility (i.e. near zero circulation of influenza ...)", NCT02547142 "Study
# futility with regards to recruitment", NCT00782834 "Stopped early for futility, unable to meet accrual goals".
_RUNNING_FUTILITY = re.compile(
    r"\boperational(ly)? futil\w*|\b(enrol\w*|recruit\w*|accrual) futil\w*|\bfutil\w* (with regards? to|regarding|in terms of|due to|because of|of) (\w+ ){0,2}(recruit\w*|enrol\w*|accrual|feasibility)"
    r"|\bfutil\w*[^.;]{0,20}\bunable to (meet|reach|achieve|complete) (the |its |our )?(planned |target(ed)? |projected )?(accrual|enrol\w*|recruit\w*)"
    r"|\b(unable|failure|failed) to (meet|reach|achieve) (the |its |our )?(planned |target(ed)? |projected )?(accrual|enrol\w*|recruit\w*) (goals?|targets?|numbers?)[^.;]{0,30}\bfutil\w*",
    re.I,
)
# Recruitment or running the trial named as a problem, not as the action taken ("enrollment was terminated").
_RUNNING_WORDS = re.compile(
    r"\bfeasib\w*|\boperational\w*|\blogistic\w*"
    r"|\b(difficult\w*|challeng\w*|problems?|slow|low|poor|insufficient|inadequate) (with |in )?(\w+ ){0,2}(recruit\w*|accrual|enrol\w*)"
    r"|\b(recruit\w*|accrual|enrol\w*) (\w+ ){0,3}(difficult\w*|challeng\w*|problems?|slow|low|poor|insufficient|inadequate|(almost )?nil)\b", re.I)
_NO_ASSESSMENT = re.compile(
    r"\bwould not (allow|permit) (for )?(a )?(meaningful|reliable|valid|proper) (assessment|evaluation|analysis|test)"
    r"|\btoo (low|high|mild|few) to (be able (to )?)?(demonstrate|show|detect|assess|evaluate|measure)"
    r"|\bno (impact|effect) (to|on) (\w+ ){0,2}exposure\b"
    r"|\b(not|unable to) (be )?(able to )?(assess|evaluate|measure) (the )?(treatment |drug |study )?effect",
    re.I,
)
_HARM_DOUBTED = re.compile(
    r"\blater (found|determined|shown|considered|deemed|judged|confirmed) (to be |as )?(negligible|unrelated|not related|non-?related|not (drug|treatment)[- ]related|unfounded|a false alarm)"
    r"|\bunknown (if|whether) (it|this|they|these|the deaths?|the events?) (represented|represents|was|were|is|are) (a |any )?(real )?(safety )?(risk|signal|concern|related)",
    re.I,
)


def running_futility(text: str) -> str | None:
    """The phrase saying the futility is about recruiting or running the trial, not the treatment, or None."""
    m = _RUNNING_FUTILITY.search(text or "")
    return m.group(0) if m else None


def futility_unclear(text: str) -> str | None:
    """Futility given beside recruitment or feasibility words, with no failure of the treatment stated apart
    from the word futility itself ("Futility and limited feasibility", NCT01275976), or None."""
    t = text or ""
    if not re.search(r"futil", t, re.I) or not _RUNNING_WORDS.search(t) or not failure_statement(t):
        return None  # no failure read at all is a different hold (the stop reason does not say the treatment failed)
    if failure_statement(re.sub(r"(?i)\b(futil\w*|futility analysis)\b", " ", t)):
        return None
    return _RUNNING_WORDS.search(t).group(0)


def no_assessment(text: str) -> str | None:
    """The phrase saying the trial could not assess the effect at all (NCT06659289, NCT00773890, NCT03587363), or None."""
    m = _NO_ASSESSMENT.search(text or "")
    return m.group(0) if m else None


def harm_doubted(text: str) -> str | None:
    """The phrase in which the sponsor doubts the harm it stopped for (NCT05631431, NCT04390152), or None."""
    m = _HARM_DOUBTED.search(text or "")
    return m.group(0) if m else None


def outside_evidence(text: str) -> str | None:
    """The first phrase showing the reason rests on evidence from outside this trial, or None."""
    m = _OUTSIDE.search(text or "")
    return m.group(0) if m else None


# ----- mapper 0.10 (baseline reader audit, 1 Dec 2026) -----
# A stop because the treatment did better: NCT03100409 "the interim analysis found that subjects in the experimental group
# had less gastrointestinal toxicity", classed as safety and counted against a diet that reduced toxicity.
_BENEFIT = re.compile(
    r"\b(experimental|intervention|treatment|treated|study|active|investigational)\s+(group|arm)s?\b[^.;]{0,30}?"
    r"\b(had|showed|has|have|with|experienced)\b[^.;]{0,15}?\b(significantly\s+)?(less|fewer|lower|reduced|decreased)\b[^.;]{0,40}?"
    r"\b(toxicit\w*|adverse|side[- ]effects?|complications?|pain|infections?|mortality|deaths?|events?|symptoms?)", re.I)
# A pilot's stop/go or progression criteria not met: NCT04610879 "Following the internal pilot, the study did not meet
# prespecified stop/go criteria for continuation" (5 enrolled), read as futility; such criteria are mostly about recruiting.
_PILOT = re.compile(r"\b(stop[/-]go|go[/-]no[- ]go|progression criteria|(internal|external|feasibility) pilot\b[^.;]{0,80}?\b(criteria|targets?|milestones?))", re.I)


def benefit_statement(text: str) -> str | None:
    """The phrase saying the group under test did better, or None."""
    m = _BENEFIT.search(text or "")
    return m.group(0) if m else None


def pilot_criteria(text: str) -> str | None:
    """The phrase naming a pilot's stop/go or progression criteria, or None."""
    m = _PILOT.search(text or "")
    return m.group(0) if m else None


# ----- mapper 0.10.1 (re-audit c1: a stop counted although nobody received the treatment) -----
_NO_ONE_TREATED = re.compile(
    r"\b(no|none of the|not a single) (patients?|participants?|subjects?|volunteers?) (were |was |had been |has been )?(ever )?"
    r"(dosed|treated|randomi[sz]ed|enrolled and treated|exposed|received (the )?(study )?(drug|treatment|intervention|vaccine))\b"
    r"|\bnobody (was |were |had been )?(dosed|treated|randomi[sz]ed)\b|\bbefore any (patients?|participants?|subjects?) (was |were )?(dosed|treated|randomi[sz]ed)\b"
    r"|\bno (dosing|treatment) (took place|occurred|was given)\b", re.I)


# ----- mapper 0.11 (round-2 audit): which kind of failure the registry's words state -----
# The classifier's label is shown beside the registry's own words, so it must agree with them: "high rate of morbidity and
# mortality" labelled lack of efficacy (NCT01653418, 6 of 8 complete responses); "lack of activity and G3-4 toxicity" labelled
# safety alone, which loses the efficacy failure.
_EFFICACY_FAIL = re.compile(
    r"futil\w*|\black(ed|ing|s)? (of|in) " + _W + _EFFECT + r"|\b(no|without|absence of) " + _W + r"(efficacy|benefit|effect|effectiveness|activity|improvement|superiority|response)"
    r"|\bnot (sufficiently |significantly |adequately |clinically |more )?(effective|efficacious|superior|beneficial|active|better)\b"
    r"|\b(did|does|do|would|could|will|was|were|is|has|have|had) not (\w+ )?(meet|reach|show|demonstrate|achieve|improve|confirm|prove|separate|differ|work|be met|been met|met|reached|shown|demonstrated|achieved)\b"
    r"|\b(failed|fail|fails|failure|unable) to (meet|reach|show|demonstrate|achieve|improve|confirm|prove|separate)"
    r"|\bmiss(ed|es|ing)? (\w+ )?(its |the |their |a )?(primary |main )?(efficacy )?(end ?points?|objectives?)"
    r"|unlikely to (meet|reach|show|demonstrate|achieve|succeed|be (successful|positive|effective))"
    r"|\b(ineffective|inefficac\w*|ineffectiveness)\b|\bnegative (study|trial|results?|outcomes?|findings?|data|efficacy)"
    r"|(?<!non-)(?<!non)(?<!non )\b(inferior|inferiority)\b|\b(insufficient|inadequate|minimal|poor|low|limited|modest|marginal|disappointing) "
    r"(clinical |therapeutic |treatment |anti-?tumou?r |preliminary |interim )?(efficacy|benefit|activity|response|responses|effect)\b"
    r"|\bno (clinical(ly)? |statistical(ly)? |significant |meaningful |apparent |sufficient |therapeutic |treatment |objective )*(benefit|efficacy|improvement|response|responses|activity|superiority)\b"
    # round 4 (L-ctgov-41): NCT00589693 "Observed lower cure rates and higher mortality rates", NCT01813643 "Effects of
    # aripiprazole was not obvious and showed adverse reaction obviously" were read as harm alone
    r"|\b(lower|reduced|worse|poorer|decreased) (cure|response|remission|survival|success|healing) rates?\b"
    r"|\beffects? (of [\w-]+ )?(was|were|is|are) not (obvious|evident|apparent|significant|clear|observed)\b",
    re.I)
_HARM = re.compile(
    r"\b(toxicit\w*|toxic|hepatotox\w*|cardiotox\w*|nephrotox\w*|neurotox\w*)\b|\b(adverse|serious) (events?|reactions?|effects?)\b|\b(SAEs?|SUSARs?)\b"
    r"|\bsafety (concerns?|issues?|signals?|reasons?|findings?|problems?|risks?|events?)\b|\b(deaths?|died|fatal\w*|mortality|morbidity|life-threatening)\b"
    r"|\bside[- ]effects?\b|\b(intoleran\w*|poorly tolerated|not tolerated)\b|\bdose[- ]limiting\b|\b(harm|harmful|unsafe)\b"
    # mapper 0.13 (L-ctgov-55): DF000000022408 "Poor tolerability of medication and no preliminary efficacy"
    r"|\bpoor(ly)? tolerab\w*|\bunacceptable tolerab\w*|\btolerability (issues?|concerns?|problems?)\b"
    r"|\b(complications?|bleeding|haemorrhage|hemorrhage|thrombo\w*|embolism|hepatic injury|liver injury)\b", re.I)


def efficacy_failure(text: str) -> str | None:
    """The phrase stating the treatment did not work, or None."""
    m = _EFFICACY_FAIL.search(_RULED_OUT.sub(" ", _NO_REPLY.sub(" ", text or "")))
    return m.group(0) if m else None


def harm_statement(text: str) -> str | None:
    """The phrase stating harm, or None."""
    m = _HARM.search(_RULED_OUT.sub(" ", text or ""))
    return m.group(0) if m else None


def no_one_treated(text: str) -> str | None:
    """The phrase saying nobody received the treatment, or None."""
    m = _NO_ONE_TREATED.search(text or "")
    return m.group(0) if m else None


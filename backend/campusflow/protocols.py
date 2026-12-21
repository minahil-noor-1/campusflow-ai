"""Validated local ACL-style coordination and a limited KQML projection.

Not a network implementation of the FIPA specifications. State transitions are
checked at the actual simulation message boundary, before a message is recorded.
"""
from __future__ import annotations

import json
from dataclasses import dataclass


class ProtocolViolation(ValueError):
    pass


@dataclass
class Conversation:
    state: str
    first: str
    previous: str
    office: str


class ProtocolLedger:
    def __init__(self):
        self.sessions: dict[str,Conversation]={}
        self.operator_approved=False
        self.awarded: str | None=None

    def accept(self,event:dict) -> dict:
        p=event["performative"]; sender=event["sender"]; receiver=event["receiver"]
        office=event.get("office"); msg=f"m-{event['id']:05d}"; protocol=event.get("protocol")
        conversation=f"activity/{event.get('student') or office or 'campus'}"
        interaction="local-activity"
        state="observed"; reply=None
        if protocol=="subscribe":
            conversation=f"subscribe/{office}";interaction="fipa-subscribe"
            current=self.sessions.get(conversation)
            if p=="SUBSCRIBE" and current is None and sender=="coordinator" and receiver==office:
                current=Conversation("requested",msg,msg,office)
                self.sessions[conversation]=current
            elif p=="AGREE" and current and current.state=="requested" and sender==office and receiver=="coordinator":
                reply=current.previous;current.state="active";current.previous=msg
            elif p=="INFORM" and current and current.state=="active" and sender==office and receiver=="coordinator":
                reply=current.first;current.previous=msg
            else: raise ProtocolViolation("Invalid Subscribe transition or participants")
            state=current.state
        elif protocol=="contract-net" and (sender=="operator" or receiver=="operator"):
            conversation="operator/reserve";interaction="fipa-request"
            current=self.sessions.get(conversation)
            if p=="REQUEST" and not current and sender=="coordinator" and receiver=="operator":
                if not any(c.state=="proposed" and c.office==office for k,c in self.sessions.items() if k.startswith("reserve/")):
                    raise ProtocolViolation("Reserve approval requested without proposal")
                current=Conversation("requested",msg,msg,office);self.sessions[conversation]=current
            elif p in {"AGREE","REFUSE"} and current and current.state=="requested" and sender=="operator" and receiver=="coordinator" and office==current.office:
                reply=current.previous;current.state="authorized" if p=="AGREE" else "declined";current.previous=msg
                self.operator_approved=p=="AGREE"
            else: raise ProtocolViolation("Invalid operator authorization transition")
            state=current.state
        elif protocol=="contract-net":
            conversation=f"reserve/{office}";interaction="fipa-contract-net"
            current=self.sessions.get(conversation)
            if p=="CFP" and current is None and sender=="coordinator" and receiver==office:
                current=Conversation("solicited",msg,msg,office);self.sessions[conversation]=current
            elif p in {"PROPOSE","REFUSE"} and current and current.state=="solicited" and sender==office and receiver=="coordinator":
                reply=current.previous;current.state="proposed" if p=="PROPOSE" else "refused";current.previous=msg
            elif p in {"ACCEPT_PROPOSAL","REJECT_PROPOSAL"} and current and current.state=="proposed" and sender=="coordinator" and receiver==office:
                operator=self.sessions.get("operator/reserve")
                if not operator or operator.state not in {"authorized","declined"}:raise ProtocolViolation("Proposal cannot be decided before operator response")
                if p=="ACCEPT_PROPOSAL":
                    if not self.operator_approved or operator.office!=office or self.awarded is not None:raise ProtocolViolation("Unauthorized or duplicate reserve award")
                    self.awarded=office
                reply=current.previous;current.state="accepted" if p=="ACCEPT_PROPOSAL" else "rejected";current.previous=msg
            elif p in {"INFORM","FAILURE"} and current and current.state=="accepted" and sender==office and receiver=="coordinator":
                reply=current.previous;current.state="completed" if p=="INFORM" else "failed";current.previous=msg
            elif p=="INFORM" and current and current.state=="completed" and sender==office and receiver=="coordinator":
                # Expiry is lifecycle telemetry, not a second Contract Net completion.
                conversation=f"reserve-status/{office}";interaction="local-notification";state="expired"
            elif p=="FAILURE" and current and current.state=="rejected" and self.operator_approved and sender==office and receiver=="coordinator":
                conversation=f"reserve-status/{office}";interaction="local-notification";state="unavailable"
            else: raise ProtocolViolation("Invalid Contract Net transition or participants")
            if interaction=="fipa-contract-net":state=current.state
        content={"text":event["text"],**{k:event[k] for k in ("queue","status","score") if k in event}}
        envelope={"message_id":msg,"performative":p.lower().replace("_","-"),"sender":sender,"receiver":receiver,
                  "conversation_id":conversation,"protocol":interaction,"language":"json","ontology":"campusflow",
                  "reply_with":msg,"in_reply_to":reply,"content":content,"state":state,"validated":True}
        # Defined semantic mappings only. No invented equivalence for contract bid/accept.
        mapping={"INFORM":"tell","REQUEST":"achieve","SUBSCRIBE":"subscribe"}
        kqml=mapping.get(p)
        if kqml:
            body=json.dumps(content,ensure_ascii=False)
            envelope["kqml"]=f'({kqml} :sender {sender} :receiver {receiver} :reply-with {msg}'+(f' :in-reply-to {reply}' if reply else '')+f' :language json :ontology campusflow :content {json.dumps(body,ensure_ascii=False)})'
        return envelope


def verify_protocols(events:list[dict]) -> dict:
    ledger=ProtocolLedger();errors=[];checked=0
    for event in events:
        try:
            expected=ledger.accept(event)
            if event.get("acl")!=expected:raise ProtocolViolation("Envelope differs from validated transition")
            checked+=1
        except (ProtocolViolation,KeyError,TypeError,ValueError) as exc:
            errors.append({"id":event.get("id"),"error":str(exc)})
    return {"checked":checked,"total":len(events),"passed":not errors,"violations":errors,
            "conversations":[{"id":key,"state":value.state} for key,value in ledger.sessions.items()]}

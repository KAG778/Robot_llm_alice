from pocketflow import Node
from brain.schemas.instruction import Instruction
from brain.schemas.context_selection import AlignedIntentSequence
import re


class EntityLinkerNode(Node):
    """Link entities in instruction to world objects.

    Now reads from aligned_intent_sequence (L0.5 output) if available,
    otherwise falls back to regex-based extraction.
    """

    def prep(self, shared):
        instruction = shared.get("current_instruction")
        aligned_seq = shared.get("aligned_intent_sequence")
        history = shared.get("Session_Context", {}).get("history_stack", [])
        return instruction, aligned_seq, history

    def exec(self, inputs):
        instruction, aligned_seq, history = inputs

        # If we have aligned entities from L0.5, use them
        if isinstance(aligned_seq, AlignedIntentSequence) and aligned_seq.aligned_entities:
            entities = {}
            for name, aligned in aligned_seq.aligned_entities.items():
                # Convert AlignedEntity to simple dict format for L2 compatibility
                entities[name] = {
                    "raw_name": aligned.raw_name,
                    "world_id": aligned.world_id,
                    "position": aligned.position,
                    "properties": aligned.properties,
                    "confidence": aligned.confidence,
                    "sources": aligned.sources
                }
            # Also extract target/location for backward compatibility
            for intent in aligned_seq.intents:
                if "object" in intent.args:
                    entities["target"] = intent.args["object"]
                if "location" in intent.args:
                    entities["location"] = intent.args["location"]
            return entities

        # Fallback: regex-based extraction
        if not isinstance(instruction, Instruction):
            return {}

        content = instruction.content
        entities = {}

        # Extract color + object patterns
        color_match = re.search(r'(红色|蓝色|绿色|黄色|白色|黑色)', content)
        object_match = re.search(r'(盒子|瓶子|杯子|书|手机)', content)

        if color_match and object_match:
            entities["target"] = f"{color_match.group(1)}_{object_match.group(1)}"
        elif object_match:
            entities["target"] = object_match.group(1)

        # Extract location patterns
        location_match = re.search(r'(桌子|椅子|地上|架子)', content)
        if location_match:
            entities["location"] = location_match.group(1)

        return entities

    def post(self, shared, prep_res, exec_res):
        if "Session_Context" not in shared:
            shared["Session_Context"] = {}
        shared["Session_Context"]["current_entities"] = exec_res
        return "default"

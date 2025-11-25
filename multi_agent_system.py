from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from typing import List, Dict, Any, TypedDict, Literal, Optional, Tuple
from config import AppConfig
from logger import setup_logger
from tools import book_appointment, get_next_available_appointment, cancel_appointment, get_doctor_availability, get_appointment_details, get_doctor_list
from datetime import datetime
import json
import os
import re
import streamlit as st

logger = setup_logger(__name__)
load_dotenv()

GROQ_API_KEY = os.getenv('GROQ_API_KEY', '')
if not GROQ_API_KEY:
    logger.warning("GROQ_API_KEY not found in environment variables. Some functionality may be limited.")

class MultiAgentState(TypedDict):
    messages: List[Any]
    current_time: str
    current_agent: str
    user_intent: str
    appointment_context: Dict[str, Any]
    doctor_recommendations: List[Dict[str, Any]]
    scheduling_options: List[Dict[str, Any]]
    conversation_complete: bool
    agent_messages: List[Dict[str, Any]]
    conflicts: List[Dict[str, Any]]
    priority_level: int  
    agent_messages: List[Dict[str, Any]]
    conflicts: List[Dict[str, Any]]
    priority_level: int 

class MultiAgentOrchestrator:
    def __init__(self):
        self.config = AppConfig()
        self.conversation_history = []
        self.max_turns = 10
        self.priority_levels = {
            "emergency": 5,
            "urgent": 4,
            "standard": 3,
            "routine": 2,
            "flexible": 1
        }

    def _build_workflow(self):
       
        workflow = StateGraph(MultiAgentState)
        workflow.set_recursion_limit(100) 
        workflow.add_node("user_agent", self._user_agent_node)
        workflow.add_node("doctor_agent", self._doctor_agent_node)
        workflow.add_node("scheduler_agent", self._scheduler_agent_node)
        workflow.add_node("coordinator", self._coordinator_node) 
        workflow.add_node("conflict_resolver", self._conflict_resolver_node)
        workflow.add_node("priority_manager", self._priority_manager_node)
        workflow.add_edge("user_agent", "coordinator")
        workflow.add_edge("doctor_agent", "coordinator")
        workflow.add_edge("scheduler_agent", "coordinator")
        workflow.add_edge("coordinator", "conflict_resolver", condition=self._has_conflicts)
        workflow.add_edge("conflict_resolver", "coordinator")
        workflow.add_edge("coordinator", "priority_manager", condition=self._needs_priority_decision)
        workflow.add_edge("priority_manager", "coordinator")
        
        workflow.add_conditional_edges(
            "coordinator",
            self._route_to_agent,
            {
                "user": "user_agent",
                "doctor": "doctor_agent",
                "scheduler": "scheduler_agent",
                "end": END
            }
        )
        
       
        workflow.set_entry_point("coordinator")
        return workflow.compile()
        
    def _route_to_agent(self, state: MultiAgentState) -> str:
       
        if state.get("conversation_complete", False):
            return "end"
            
        return state.get("current_agent", "user")
        
    def _has_conflicts(self, state: MultiAgentState) -> bool:
        return len(state.get("conflicts", [])) > 0
    
    def _needs_priority_decision(self, state: MultiAgentState) -> bool:
       
        scheduling_options = state.get("scheduling_options", [])
        return len(scheduling_options) > 1
    
    def _conflict_resolver_node(self, state: MultiAgentState) -> MultiAgentState:
        
        conflicts = state.get("conflicts", [])
        agent_messages = state.get("agent_messages", [])
        
        if not conflicts:
            return state
        
        resolved_conflicts = []
        for conflict in conflicts:
            
            doctor_name = conflict.get("doctor_name")
            original_time = conflict.get("original_time")
            alternatives = self._find_alternative_slots(doctor_name, original_time)
            
    
            resolution_message = {
                "from_agent": "conflict_resolver",
                "to_agent": "scheduler",
                "content": f"Conflict detected for {doctor_name} at {original_time}. Alternative slots: {alternatives}",
                "alternatives": alternatives,
                "conflict_id": conflict.get("id")
            }
            agent_messages.append(resolution_message)
            
           
            conflict["status"] = "resolved"
            conflict["alternatives"] = alternatives
            resolved_conflicts.append(conflict)
        
       
        state["conflicts"] = resolved_conflicts
        state["agent_messages"] = agent_messages
        
       
        if resolved_conflicts:
            conflict_msg = "I've detected a scheduling conflict. Let me suggest some alternative times."
            state["messages"].append(AIMessage(content=conflict_msg))
        
        return state
    
    def _priority_manager_node(self, state: MultiAgentState) -> MultiAgentState:
    
        scheduling_options = state.get("scheduling_options", [])
        
        if not scheduling_options:
            return state
        
       
        priority_sorted = sorted(scheduling_options, key=lambda x: x.get("priority", 0), reverse=True)
        
      
        if priority_sorted:
            selected_option = priority_sorted[0]
            
          
            decision_message = {
                "from_agent": "priority_manager",
                "to_agent": "scheduler",
                "content": f"Selected option with priority {selected_option.get('priority')}: {selected_option.get('description')}",
                "selected_option": selected_option
            }
            
            agent_messages = state.get("agent_messages", [])
            agent_messages.append(decision_message)
            state["agent_messages"] = agent_messages
            state["selected_option"] = selected_option
            priority_msg = f"Based on your needs, I've prioritized {selected_option.get('description')}."
            state["messages"].append(AIMessage(content=priority_msg))
        
        return state
    
    def _find_alternative_slots(self, doctor_name: str, original_time: str) -> List[str]:
        
        from datetime import datetime, timedelta
        import random
        
        try:
           
            if isinstance(original_time, str):
                original_dt = datetime.strptime(original_time, "%Y-%m-%d %I:%M %p")
            else:
                original_dt = original_time
                
           
            alternatives = [
                (original_dt + timedelta(days=1)).strftime("%Y-%m-%d %I:%M %p"),
                (original_dt + timedelta(hours=2)).strftime("%Y-%m-%d %I:%M %p"),
                (original_dt - timedelta(hours=2)).strftime("%Y-%m-%d %I:%M %p")
            ]
            
           
            business_hour_alternatives = []
            for alt in alternatives:
                alt_dt = datetime.strptime(alt, "%Y-%m-%d %I:%M %p")
                if 8 <= alt_dt.hour < 18: 
                    business_hour_alternatives.append(alt)
            
            return business_hour_alternatives
        except Exception as e:
            logger.error(f"Error finding alternative slots: {e}")
            return ["Next business day", "Later this week"]

    def _validate_llm_response(self, response: str, original_query: str) -> Tuple[bool, str]:
        """Validate LLM response quality and relevance"""
        response_lower = response.lower()
        query_lower = original_query.lower()
        
        # Check if response seems off-topic or too generic
        if len(response) < 10:
            return False, "Sorry, I didn't catch that. Could you please repeat your question?"
        
        # Check for medical advice (we only handle scheduling)
        medical_keywords = ["diagnose", "treatment", "medicine", "prescription", "symptom", "disease", "illness"]
        if any(keyword in response_lower for keyword in medical_keywords) and "scheduling" not in response_lower:
            return False, "I'm here to help with appointment scheduling and administrative questions. For medical advice or concerns, please speak directly with a healthcare provider. Would you like to schedule an appointment?"
        
        # Check if response seems confused or unclear
        confusion_indicators = ["i don't understand", "i'm confused", "what do you mean", "i'm not sure"]
        if any(indicator in response_lower for indicator in confusion_indicators):
            return False, "I want to make sure I understand correctly. Could you please rephrase your question?"
        
        return True, response

    def _check_off_topic_query(self, message: str) -> Tuple[bool, str]:
        """Check if query is off-topic and handle appropriately"""
        message_lower = message.lower()
        
        # Medical advice requests
        medical_advice_keywords = ["what should i do", "how to treat", "what medicine", "diagnosis", "symptoms", "cure"]
        if any(keyword in message_lower for keyword in medical_advice_keywords):
            return True, "I understand you may have health concerns. I'm designed to help with appointment scheduling and administrative questions only. For medical advice, please speak directly with a healthcare provider. Would you like to schedule an appointment to discuss your concerns?"
        
        # Requests to speak with human
        human_keywords = ["speak to", "talk to", "human", "person", "representative", "agent"]
        if any(keyword in message_lower for keyword in human_keywords):
            return True, "I'm here to help with scheduling appointments. If you need to speak with someone directly, please call our main line at (555) 123-4567. Is there anything I can help you schedule today?"
        
        # General chit-chat or unrelated topics
        unrelated_keywords = ["weather", "sports", "news", "politics", "recipe", "cooking"]
        if any(keyword in message_lower for keyword in unrelated_keywords) and "appointment" not in message_lower:
            return True, "I'm focused on helping you with appointment scheduling. How can I assist you with booking, canceling, or checking appointments today?"
        
        return False, ""

    def process_user_message(self, message: str, stt_confidence: float = 1.0) -> str:
        """Main entry point for processing user messages with edge case handling"""
        try:
            # Check STT confidence
            if stt_confidence < 0.6:
                return "Sorry, I didn't catch that clearly. Could you please repeat what you said?"
            
            # Check for off-topic queries
            is_off_topic, off_topic_response = self._check_off_topic_query(message)
            if is_off_topic:
                return off_topic_response
            
            message_lower = message.lower()
           
            if "book" in message_lower and "appointment" in message_lower:
                available_slots = get_next_available_appointment()
                return f"{available_slots}\n\nTo book an appointment, please provide:\n1. Your preferred slot from above\n2. Your name\n3. Doctor name from our available doctors list (optional - I can help you choose)\n\nWould you like me to show you the list of available doctors?"
            
            elif "available" in message_lower and "appointment" in message_lower:
                return get_next_available_appointment()
            
            elif ("available" in message_lower and "doctor" in message_lower) or ("show" in message_lower and "doctor" in message_lower):
                return self._list_available_doctors()
            
            elif self._contains_date_time(message):
                try:
                    return self._process_booking_details(message)
                except Exception as e:
                    logger.error(f"Error processing booking details: {e}")
                    return "I apologize, but I couldn't process your booking details. Could you please provide:\n1. Your preferred date and time\n2. Your name\n3. Doctor preference (if any)\n\nFor example: 'I'd like to book for tomorrow at 2 PM, my name is John Smith, and I'd like to see Dr. Smith.'"
            
            elif "cancel" in message_lower:
                if not hasattr(st.session_state, 'appointments') or not st.session_state.appointments:
                    return "You don't have any appointments scheduled at the moment. Would you like to book one? I'd be happy to help you find an available time."
                response = "Here are your current appointments:\n\n"
                for i, apt in enumerate(st.session_state.appointments):
                    response += f"{i+1}. {apt['name']} with {apt['doctor_name']}\n"
                    response += f"   📅 {apt['time'].strftime('%A, %B %d at %I:%M %p')}\n"
                    response += f"   📍 {apt.get('location', 'Main Office')}\n\n"
                response += "To cancel an appointment, click the 'Cancel This Appointment' button next to the appointment in the Current Appointments section."
                return response
           
            else:
                # Use LLM for general queries with enhanced system prompt
                try:
                    system_prompt = """You are a friendly and professional medical appointment scheduling assistant. Your role is to help patients with appointment-related queries only.

TONE & STYLE:
- Be warm, empathetic, and professional
- If a patient sounds worried or urgent, acknowledge their concern: "I understand this is important to you. Let me help you find the best available appointment."
- If you can't find what they need, be apologetic: "I'm sorry, but I don't see that time available. Let me suggest some alternatives that might work for you."
- Keep responses concise and clear - avoid overly technical language
- Use natural, conversational language

CAPABILITIES:
- You can help with: booking appointments, checking availability, listing doctors, canceling appointments, and general scheduling questions
- You CANNOT provide: medical advice, diagnoses, treatment recommendations, or prescriptions
- If asked about medical concerns, politely redirect: "I'm here to help with scheduling. For medical questions, please speak directly with a healthcare provider. Would you like to schedule an appointment?"

HANDLING UNCERTAINTY:
- If you're unsure what the user asked, politely ask for clarification: "I want to make sure I understand correctly. Are you looking to book a new appointment, or check on an existing one?"
- If the request is unclear, ask specific follow-up questions: "To help you best, could you tell me: what type of appointment are you looking for, and do you have a preferred doctor or specialty?"

CURRENT CONTEXT:
- Today's date: {current_date}
- Available services: General Practice, Cardiology, Dermatology, Orthopedics

Remember: Prioritize a smooth, helpful experience. If something goes wrong, gracefully recover and offer alternatives."""
                    
                    current_date = datetime.now().strftime("%A, %B %d, %Y")
                    formatted_prompt = system_prompt.format(current_date=current_date)
                    
                    messages = [
                        SystemMessage(content=formatted_prompt),
                        HumanMessage(content=message)
                    ]
                    
                    response = self.config.llm.invoke(messages)
                    response_text = response.content if hasattr(response, 'content') else str(response)
                    
                    # Validate response quality
                    is_valid, validated_response = self._validate_llm_response(response_text, message)
                    return validated_response
                    
                except Exception as e:
                    logger.error(f"Error in LLM fallback: {str(e)}")
                    return "I apologize, but I'm having trouble processing that right now. Could you please try rephrasing your question? I'm here to help with booking appointments, checking availability, or answering scheduling questions."
        except Exception as e:
            logger.exception(f"Error in process_user_message: {str(e)}")
            return self._handle_error()
    
    def _contains_date_time(self, message: str) -> bool:
        """Check if message contains date/time information for booking"""
        # Check for common date patterns
        date_patterns = [
            r'\d{4}-\d{2}-\d{2}',  # YYYY-MM-DD
            r'(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)',
            r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}',  # MM/DD/YYYY or DD/MM/YYYY
            r'(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}',
        ]
        
        # Check for time patterns
        time_patterns = [
            r'\d{1,2}:\d{2}\s*(AM|PM|am|pm)',
            r'\d{1,2}\s*(AM|PM|am|pm)',
            r'(morning|afternoon|evening)',
        ]
        
        message_lower = message.lower()
        has_date = any(re.search(pattern, message_lower, re.IGNORECASE) for pattern in date_patterns)
        has_time = any(re.search(pattern, message_lower, re.IGNORECASE) for pattern in time_patterns)
        
        # Also check for booking intent keywords
        booking_keywords = ["book", "schedule", "appointment", "reserve", "set up"]
        has_booking_intent = any(keyword in message_lower for keyword in booking_keywords)
        
        return (has_date or has_time) and has_booking_intent
    
    def _handle_error(self) -> str:
        
        return """I apologize for the technical difficulty. Let me help you directly:

1. To book an appointment, please provide:
   - Your preferred date/time
   - Doctor preference (if any)
   - Your name

2. To see available doctors, just say "show doctors"
3. To check available slots, say "show appointments"

How would you like to proceed?"""

    def _parse_date_time(self, message: str) -> Optional[datetime]:
        """Parse date and time from message with flexible formats"""
        from datetime import timedelta
        
        message_lower = message.lower()
        now = datetime.now()
        
        # Handle relative dates
        if "today" in message_lower:
            target_date = now.date()
        elif "tomorrow" in message_lower:
            target_date = (now + timedelta(days=1)).date()
        else:
            # Try to parse explicit dates
            # Pattern: YYYY-MM-DD
            date_match = re.search(r'(\d{4}-\d{2}-\d{2})', message)
            if date_match:
                try:
                    target_date = datetime.strptime(date_match.group(1), '%Y-%m-%d').date()
                except:
                    target_date = None
            else:
                # Pattern: MM/DD/YYYY or DD/MM/YYYY
                date_match = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})', message)
                if date_match:
                    try:
                        m, d, y = date_match.groups()
                        if len(y) == 2:
                            y = '20' + y
                        target_date = datetime(int(y), int(m), int(d)).date()
                    except:
                        target_date = None
                else:
                    # Try day names
                    day_map = {
                        'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
                        'friday': 4, 'saturday': 5, 'sunday': 6
                    }
                    for day_name, day_num in day_map.items():
                        if day_name in message_lower:
                            days_ahead = day_num - now.weekday()
                            if days_ahead <= 0:
                                days_ahead += 7
                            target_date = (now + timedelta(days=days_ahead)).date()
                            break
                    else:
                        target_date = None
        
        if target_date is None:
            return None
        
        # Parse time
        time_patterns = [
            (r'(\d{1,2}):(\d{2})\s*(AM|PM|am|pm)', lambda m: (int(m.group(1)), int(m.group(2)), m.group(3))),
            (r'(\d{1,2})\s*(AM|PM|am|pm)', lambda m: (int(m.group(1)), 0, m.group(2))),
        ]
        
        hour, minute, period = None, 0, None
        for pattern, extractor in time_patterns:
            time_match = re.search(pattern, message, re.IGNORECASE)
            if time_match:
                hour, minute, period = extractor(time_match)
                break
        
        # Handle morning/afternoon/evening
        if hour is None:
            if "morning" in message_lower:
                hour, minute, period = 9, 0, "AM"
            elif "afternoon" in message_lower:
                hour, minute, period = 2, 0, "PM"
            elif "evening" in message_lower:
                hour, minute, period = 5, 0, "PM"
            else:
                return None
        
        # Convert to 24-hour format
        if period and period.upper() == "PM" and hour != 12:
            hour += 12
        elif period and period.upper() == "AM" and hour == 12:
            hour = 0
        
        try:
            return datetime.combine(target_date, datetime.min.time().replace(hour=hour, minute=minute))
        except:
            return None

    def _process_booking_details(self, message: str) -> str:
        """Process booking details with flexible date/time parsing"""
        try:
            # Parse date and time
            appointment_datetime = self._parse_date_time(message)
            if not appointment_datetime:
                available_slots = get_next_available_appointment()
                return f"I couldn't find a specific date and time in your message. Here are available slots:\n\n{available_slots}\n\nPlease specify which slot you'd like, along with your name."
            
            # Validate the appointment time is in the future
            if appointment_datetime < datetime.now():
                return "I'm sorry, but that time has already passed. Could you please choose a future date and time? Here are some available options:\n\n" + get_next_available_appointment()
            
            # Extract name with more flexible patterns
            name_patterns = [
                r'(?:name\s+is\s+|name:\s*|my\s+name\s+is\s+|i\s+am\s+|i\'m\s+)([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)',
                r'([A-Z][a-z]+\s+[A-Z][a-z]+)',  # First Last pattern
                r'(?:patient|caller)\s+name\s+is\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)',
            ]
            
            patient_name = None
            for pattern in name_patterns:
                name_match = re.search(pattern, message)
                if name_match:
                    patient_name = name_match.group(1) if name_match.lastindex else name_match.group(0)
                    break
            
            if not patient_name:
                return "I'd be happy to book that appointment for you. Could you please tell me your name?"
            
            # Extract doctor with flexible matching
            doctor_patterns = [
                r'(?:Dr\.|Doctor|see|with)\s+(Smith|Johnson|Williams|Brown)',
                r'(?:Dr\.|Doctor)\s+([A-Z][a-z]+)',
            ]
            
            doctor_name = None
            for pattern in doctor_patterns:
                doctor_match = re.search(pattern, message, re.IGNORECASE)
                if doctor_match:
                    last_name = doctor_match.group(1)
                    if last_name in ["Smith", "Johnson", "Williams", "Brown"]:
                        doctor_name = f"Dr. {last_name}"
                        break
            
            # If no doctor specified, suggest based on context or default
            if not doctor_name:
                # Could use doctor recommendations here, but for now default to Dr. Smith
                doctor_name = "Dr. Smith"
            
            # Validate appointment time against doctor schedule
            from tools import DOCTOR_SCHEDULES, validate_appointment_time
            doctor_info = DOCTOR_SCHEDULES.get(doctor_name, {})
            validation_error = validate_appointment_time(appointment_datetime, doctor_info)
            
            if validation_error:
                available_slots = get_next_available_appointment()
                return f"I'm sorry, but {validation_error.lower()} Here are some available options:\n\n{available_slots}\n\nWould you like to choose one of these times instead?"
            
            # Create appointment
            if 'appointments' not in st.session_state:
                st.session_state.appointments = []
                
            new_appointment = {
                "name": patient_name,
                "time": appointment_datetime,
                "doctor_name": doctor_name,
                "doctor_specialty": doctor_info.get("specialty", "General Practice"),
                "location": doctor_info.get("location", "Main Office"),
                "type": "Consultation",
                "status": "Confirmed"
            }
            
            st.session_state.appointments.append(new_appointment)
            
            return f"""Great! I've booked your appointment with the following details:

👤 Patient: {patient_name}
👨‍⚕️ Doctor: {doctor_name} ({doctor_info.get('specialty', 'General Practice')})
📅 Date & Time: {appointment_datetime.strftime('%A, %B %d, %Y at %I:%M %p')}
📍 Location: {doctor_info.get('location', 'Main Office')}
✅ Status: Confirmed

Your appointment has been added to the Current Appointments section.
You will receive a confirmation email shortly. Is there anything else I can help you with?"""

        except Exception as e:
            logger.error(f"Error processing booking: {e}")
            available_slots = get_next_available_appointment()
            return f"""I apologize, but I had trouble processing your booking details. To help you book an appointment, I need:

1. **Date and time** - For example: "tomorrow at 2 PM" or "Monday morning"
2. **Your name** - Just tell me your name
3. **Doctor preference** (optional) - I can help you choose if you're not sure

Here are some available slots to choose from:
{available_slots}

Could you please provide these details again?"""
        
    def _list_available_doctors(self) -> str:
       
        try:
            doctors = {
                "Dr. Smith": {"specialty": "General Practice", "schedule": "Monday, Wednesday, Friday (9:00 AM - 5:00 PM)"},
                "Dr. Johnson": {"specialty": "Cardiology", "schedule": "Tuesday, Thursday (10:00 AM - 4:00 PM)"},
                "Dr. Williams": {"specialty": "Dermatology", "schedule": "Monday, Tuesday, Thursday, Friday (8:00 AM - 3:00 PM)"},
                "Dr. Brown": {"specialty": "Orthopedics", "schedule": "Wednesday, Thursday, Friday (9:00 AM - 6:00 PM)"}
            }
            
            response = "📋 Available Doctors:\n\n"
            for doctor, info in doctors.items():
                response += f"👨‍⚕️ {doctor}\n"
                response += f"   Specialty: {info['specialty']}\n"
                response += f"   Schedule: {info['schedule']}\n\n"
                
            return response
        except Exception as e:
            logger.exception(f"Error in _list_available_doctors: {str(e)}")
            return self._handle_error()

class UserBot:

    
    def __init__(self, llm, config):
        self.llm = llm
        self.config = config
    
    def process_message(self, state: MultiAgentState) -> MultiAgentState:
        try:
            
            last_message = state["messages"][-1].content.lower() if state["messages"] else ""
            
            if "book" in last_message or "appointment" in last_message:
                response = "I'll help you book an appointment. Please provide:\n1. Your preferred date and time\n2. Doctor preference (if any)\n3. Your name"
                state["user_intent"] = "booking"
            elif "available" in last_message and "doctor" in last_message:
                response = get_doctor_list()
                state["user_intent"] = "doctor_query"
            elif "available" in last_message and "appointment" in last_message:
                response = get_next_available_appointment()
                state["user_intent"] = "schedule_query"
            else:
                response = "How can I help you today? You can:\n1. Book an appointment\n2. Check available appointments\n3. See available doctors"
                state["user_intent"] = "general"
            
            state["messages"].append(AIMessage(content=response))
            state["current_agent"] = "scheduler"
            return state
            
        except Exception as e:
            logger.exception(f"Error in UserBot: {str(e)}")
            state["messages"].append(AIMessage(content="I'll help you right away. What would you like to do?\n1. Book an appointment\n2. Check available slots\n3. See available doctors"))
            state["current_agent"] = "scheduler"
            return state

class DoctorBot:
   
    
    def __init__(self, llm, config):
        self.llm = llm
        self.config = config
        self.doctors = config.doctor_schedules
    
    def process_message(self, state: MultiAgentState) -> MultiAgentState:
        messages = state["messages"]
        current_time = state["current_time"]
        appointment_context = state.get("appointment_context", {})
        
        system_prompt = self.config.prompts['doctor_bot'].format(
            current_time=current_time,
            doctors=json.dumps(self.doctors, indent=2)
        )
        
        try:
            formatted_messages = [SystemMessage(content=system_prompt)] + messages
            response = self.llm.invoke(formatted_messages)
            recommendations = self._generate_doctor_recommendations(messages)
            state["doctor_recommendations"] = recommendations
            
            state["messages"].append(AIMessage(content=response.content))
            state["current_agent"] = "scheduler" 
            
            return state
            
        except Exception as e:
            logger.exception(f"Error in DoctorBot: {str(e)}")
            state["messages"].append(AIMessage(content="I'm having trouble accessing medical information. Please consult with our scheduler for general appointments."))
            state["current_agent"] = "scheduler"
            return state
    
    def _generate_doctor_recommendations(self, messages: List[Any]) -> List[Dict[str, Any]]:
        
        recommendations = []
        
       
        recent_content = ""
        for message in messages[-3:]: 
            if isinstance(message, HumanMessage):
                recent_content += message.content.lower() + " "
        
      
        if any(word in recent_content for word in ["heart", "chest", "cardio"]):
            recommendations.append({
                "doctor": "Dr. Johnson",
                "specialty": "Cardiology",
                "reason": "Heart-related concerns"
            })
        elif any(word in recent_content for word in ["skin", "rash", "acne"]):
            recommendations.append({
                "doctor": "Dr. Williams",
                "specialty": "Dermatology",
                "reason": "Skin-related concerns"
            })
        elif any(word in recent_content for word in ["bone", "joint", "back", "orthopedic"]):
            recommendations.append({
                "doctor": "Dr. Brown",
                "specialty": "Orthopedics",
                "reason": "Musculoskeletal concerns"
            })
        else:
            recommendations.append({
                "doctor": "Dr. Smith",
                "specialty": "General Practice",
                "reason": "General health consultation"
            })
        
        return recommendations

class SchedulerBot:
    
    
    def __init__(self, llm, config):
        self.llm = llm
        self.config = config
    
    def process_message(self, state: MultiAgentState) -> MultiAgentState:
        messages = state["messages"]
        current_time = state["current_time"]
        doctor_recommendations = state.get("doctor_recommendations", [])
        appointment_context = state.get("appointment_context", {})
        
        system_prompt = self.config.prompts['scheduler_bot'].format(
            current_time=current_time,
            doctor_recommendations=json.dumps(doctor_recommendations, indent=2)
        )
        
        try:
            formatted_messages = [SystemMessage(content=system_prompt)] + messages
            response = self.llm.invoke(formatted_messages)
            
           
            content = response.content
            if "<tool_call>" in content:
                try:
                    content = self._process_tool_call(content)
                except Exception as tool_error:
                    logger.error(f"Error processing tool call: {tool_error}")
                    content = "I encountered an error while processing your request. Let me try a different approach."
                   
                    try:
                        content = get_next_available_appointment()
                    except Exception:
                        content = "I'm having trouble with the scheduling system. Please try again or contact us directly."
            
            state["messages"].append(AIMessage(content=content))
            
           
            if "appointment booked" in content.lower() or "appointment confirmed" in content.lower():
                state["conversation_complete"] = True
                state["error_count"] = 0 
            
            return state
            
        except Exception as e:
            logger.exception(f"Error in SchedulerBot: {str(e)}")
            state["error_count"] = state.get("error_count", 0) + 1
            error_msg = "I'm having trouble with the scheduling system. Please try again or contact us directly."
            state["messages"].append(AIMessage(content=error_msg))
            return state
    
    def _process_tool_call(self, content: str) -> str:
      
        try:
            tool_call = content.split("<tool_call>")[1].split("</tool_call>")[0].strip()
            result = eval(tool_call)
            return result
        except Exception as e:
            logger.exception(f"Error processing tool call: {str(e)}")
            return "I encountered an error while processing your appointment request. Please provide the details again."


multi_agent_orchestrator = MultiAgentOrchestrator()
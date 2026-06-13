package com.finagent.tools.service;

import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

@Service
public class TicketService {

    public Map<String, Object> createTicket(String ticketType, String title, Map<String, Object> payload) {
        String ticketId = "WO-" + UUID.randomUUID().toString().substring(0, 8).toUpperCase();

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("ticket_id", ticketId);
        result.put("ticket_type", ticketType);
        result.put("title", title);
        result.put("status", "submitted");
        result.put("sla_hours", 24);
        result.put("payload", payload == null ? Map.of() : payload);
        result.put("message", "工单 " + ticketId + " 已提交，预计 1 个工作日内处理。");
        return result;
    }
}

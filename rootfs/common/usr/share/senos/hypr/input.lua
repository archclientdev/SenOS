-- Chuột, bàn phím và touchpad.

-- Bố cục bàn phím do trình cài đặt ghi vào /etc/senos/keyboard-layout.
local function keyboard_layout()
    local file = io.open("/etc/senos/keyboard-layout", "r")
    if not file then
        return "us"
    end
    local layout = file:read("l")
    file:close()
    if layout and layout:match("^%a%a$") then
        return layout
    end
    return "us"
end

hl.config({
    input = {
        kb_layout    = keyboard_layout(),
        follow_mouse = 1,
        sensitivity  = 0,
        touchpad = {
            natural_scroll = true,
        },
    },
})

-- Vuốt ba ngón sang ngang để đổi không gian làm việc.
hl.gesture({
    fingers   = 3,
    direction = "horizontal",
    action    = "workspace",
})

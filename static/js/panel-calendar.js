(function(){
    const dataEl = document.getElementById('panel-data');
    let data = {};
    try {
        data = dataEl ? JSON.parse(dataEl.textContent || '{}') : {};
    } catch (e) {
        console.warn('No se pudo parsear panel-data JSON', e);
    }

    const actividadesFechas = data.actividades_fechas || [];
    const actividadesList = data.actividades || [];
    const calendarDays = document.getElementById('calendarDays');
    const eventsContainer = document.getElementById('calendarEvents');
    const calendarTitle = document.getElementById('calendarTitle');
    const prevBtn = document.getElementById('prevMonth');
    const nextBtn = document.getElementById('nextMonth');
    const clockEl = document.getElementById('calendarClock');

    let today = new Date();
    let currentMonth = today.getMonth();
    let currentYear = today.getFullYear();

    function renderCalendar(year, month){
        if (!calendarDays) return;
        calendarDays.innerHTML = '';
        const firstDay = new Date(year, month, 1);
        const startWeekday = (firstDay.getDay() + 6) % 7; // Monday=0
        const daysInMonth = new Date(year, month+1, 0).getDate();

        calendarTitle && (calendarTitle.textContent = firstDay.toLocaleString('es-ES', { month: 'long', year: 'numeric' }));

        for(let i=0;i<startWeekday;i++){
            const empty = document.createElement('div');
            empty.className = 'calendar-day empty';
            calendarDays.appendChild(empty);
        }

        function toLocalIso(date){
            const y = date.getFullYear();
            const m = String(date.getMonth()+1).padStart(2,'0');
            const d2 = String(date.getDate()).padStart(2,'0');
            return `${y}-${m}-${d2}`;
        }

        for(let d=1; d<=daysInMonth; d++){
            const cell = document.createElement('button');
            cell.className = 'calendar-day';
            cell.type = 'button';
            cell.textContent = d;
            const cellDate = new Date(year, month, d);
            const iso = toLocalIso(cellDate);
            if (actividadesFechas.indexOf(iso) !== -1) {
                cell.classList.add('has-activity');
            }
            if (cellDate.toDateString() === (new Date()).toDateString()){
                cell.classList.add('today');
            }

            cell.addEventListener('click', function(){
                document.querySelectorAll('.calendar-day.selected').forEach(el=>el.classList.remove('selected'));
                this.classList.add('selected');
                if (eventsContainer){
                    const events = actividadesList.filter(a => a.proximo_date === iso);
                    if (events.length === 0){
                        eventsContainer.textContent = 'No hay actividades para este día.';
                    } else {
                        eventsContainer.innerHTML = '';
                        events.forEach(ev=>{
                            const el = document.createElement('div');
                            el.className = 'calendar-event';
                            el.innerHTML = '<strong>'+ (ev.descripcion||'') + '</strong><div class="calendar-event-meta">'+ (ev.familiar||'') +' • '+ (ev.horario||'') +'</div>';
                            eventsContainer.appendChild(el);
                        });
                    }
                }
            });

            calendarDays.appendChild(cell);
        }

        const todayCell = calendarDays.querySelector('.calendar-day.today');
        if (todayCell){
            todayCell.classList.add('selected');
            todayCell.click();
        }
    }

    prevBtn && prevBtn.addEventListener('click', function(){
        currentMonth--; if (currentMonth < 0){ currentMonth = 11; currentYear--; }
        renderCalendar(currentYear, currentMonth);
    });
    nextBtn && nextBtn.addEventListener('click', function(){
        currentMonth++; if (currentMonth > 11){ currentMonth = 0; currentYear++; }
        renderCalendar(currentYear, currentMonth);
    });

    function updateClock(){
        const now = new Date();
        const timeStr = now.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        const dateStr = now.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' });
        if (clockEl) clockEl.textContent = dateStr + ' • ' + timeStr;
    }

    renderCalendar(currentYear, currentMonth);
    updateClock();
    setInterval(updateClock, 1000);
})();

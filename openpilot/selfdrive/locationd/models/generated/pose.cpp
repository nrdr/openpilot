#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_5015389597371492192) {
   out_5015389597371492192[0] = delta_x[0] + nom_x[0];
   out_5015389597371492192[1] = delta_x[1] + nom_x[1];
   out_5015389597371492192[2] = delta_x[2] + nom_x[2];
   out_5015389597371492192[3] = delta_x[3] + nom_x[3];
   out_5015389597371492192[4] = delta_x[4] + nom_x[4];
   out_5015389597371492192[5] = delta_x[5] + nom_x[5];
   out_5015389597371492192[6] = delta_x[6] + nom_x[6];
   out_5015389597371492192[7] = delta_x[7] + nom_x[7];
   out_5015389597371492192[8] = delta_x[8] + nom_x[8];
   out_5015389597371492192[9] = delta_x[9] + nom_x[9];
   out_5015389597371492192[10] = delta_x[10] + nom_x[10];
   out_5015389597371492192[11] = delta_x[11] + nom_x[11];
   out_5015389597371492192[12] = delta_x[12] + nom_x[12];
   out_5015389597371492192[13] = delta_x[13] + nom_x[13];
   out_5015389597371492192[14] = delta_x[14] + nom_x[14];
   out_5015389597371492192[15] = delta_x[15] + nom_x[15];
   out_5015389597371492192[16] = delta_x[16] + nom_x[16];
   out_5015389597371492192[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_1171301740521054486) {
   out_1171301740521054486[0] = -nom_x[0] + true_x[0];
   out_1171301740521054486[1] = -nom_x[1] + true_x[1];
   out_1171301740521054486[2] = -nom_x[2] + true_x[2];
   out_1171301740521054486[3] = -nom_x[3] + true_x[3];
   out_1171301740521054486[4] = -nom_x[4] + true_x[4];
   out_1171301740521054486[5] = -nom_x[5] + true_x[5];
   out_1171301740521054486[6] = -nom_x[6] + true_x[6];
   out_1171301740521054486[7] = -nom_x[7] + true_x[7];
   out_1171301740521054486[8] = -nom_x[8] + true_x[8];
   out_1171301740521054486[9] = -nom_x[9] + true_x[9];
   out_1171301740521054486[10] = -nom_x[10] + true_x[10];
   out_1171301740521054486[11] = -nom_x[11] + true_x[11];
   out_1171301740521054486[12] = -nom_x[12] + true_x[12];
   out_1171301740521054486[13] = -nom_x[13] + true_x[13];
   out_1171301740521054486[14] = -nom_x[14] + true_x[14];
   out_1171301740521054486[15] = -nom_x[15] + true_x[15];
   out_1171301740521054486[16] = -nom_x[16] + true_x[16];
   out_1171301740521054486[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_8520792694655219489) {
   out_8520792694655219489[0] = 1.0;
   out_8520792694655219489[1] = 0.0;
   out_8520792694655219489[2] = 0.0;
   out_8520792694655219489[3] = 0.0;
   out_8520792694655219489[4] = 0.0;
   out_8520792694655219489[5] = 0.0;
   out_8520792694655219489[6] = 0.0;
   out_8520792694655219489[7] = 0.0;
   out_8520792694655219489[8] = 0.0;
   out_8520792694655219489[9] = 0.0;
   out_8520792694655219489[10] = 0.0;
   out_8520792694655219489[11] = 0.0;
   out_8520792694655219489[12] = 0.0;
   out_8520792694655219489[13] = 0.0;
   out_8520792694655219489[14] = 0.0;
   out_8520792694655219489[15] = 0.0;
   out_8520792694655219489[16] = 0.0;
   out_8520792694655219489[17] = 0.0;
   out_8520792694655219489[18] = 0.0;
   out_8520792694655219489[19] = 1.0;
   out_8520792694655219489[20] = 0.0;
   out_8520792694655219489[21] = 0.0;
   out_8520792694655219489[22] = 0.0;
   out_8520792694655219489[23] = 0.0;
   out_8520792694655219489[24] = 0.0;
   out_8520792694655219489[25] = 0.0;
   out_8520792694655219489[26] = 0.0;
   out_8520792694655219489[27] = 0.0;
   out_8520792694655219489[28] = 0.0;
   out_8520792694655219489[29] = 0.0;
   out_8520792694655219489[30] = 0.0;
   out_8520792694655219489[31] = 0.0;
   out_8520792694655219489[32] = 0.0;
   out_8520792694655219489[33] = 0.0;
   out_8520792694655219489[34] = 0.0;
   out_8520792694655219489[35] = 0.0;
   out_8520792694655219489[36] = 0.0;
   out_8520792694655219489[37] = 0.0;
   out_8520792694655219489[38] = 1.0;
   out_8520792694655219489[39] = 0.0;
   out_8520792694655219489[40] = 0.0;
   out_8520792694655219489[41] = 0.0;
   out_8520792694655219489[42] = 0.0;
   out_8520792694655219489[43] = 0.0;
   out_8520792694655219489[44] = 0.0;
   out_8520792694655219489[45] = 0.0;
   out_8520792694655219489[46] = 0.0;
   out_8520792694655219489[47] = 0.0;
   out_8520792694655219489[48] = 0.0;
   out_8520792694655219489[49] = 0.0;
   out_8520792694655219489[50] = 0.0;
   out_8520792694655219489[51] = 0.0;
   out_8520792694655219489[52] = 0.0;
   out_8520792694655219489[53] = 0.0;
   out_8520792694655219489[54] = 0.0;
   out_8520792694655219489[55] = 0.0;
   out_8520792694655219489[56] = 0.0;
   out_8520792694655219489[57] = 1.0;
   out_8520792694655219489[58] = 0.0;
   out_8520792694655219489[59] = 0.0;
   out_8520792694655219489[60] = 0.0;
   out_8520792694655219489[61] = 0.0;
   out_8520792694655219489[62] = 0.0;
   out_8520792694655219489[63] = 0.0;
   out_8520792694655219489[64] = 0.0;
   out_8520792694655219489[65] = 0.0;
   out_8520792694655219489[66] = 0.0;
   out_8520792694655219489[67] = 0.0;
   out_8520792694655219489[68] = 0.0;
   out_8520792694655219489[69] = 0.0;
   out_8520792694655219489[70] = 0.0;
   out_8520792694655219489[71] = 0.0;
   out_8520792694655219489[72] = 0.0;
   out_8520792694655219489[73] = 0.0;
   out_8520792694655219489[74] = 0.0;
   out_8520792694655219489[75] = 0.0;
   out_8520792694655219489[76] = 1.0;
   out_8520792694655219489[77] = 0.0;
   out_8520792694655219489[78] = 0.0;
   out_8520792694655219489[79] = 0.0;
   out_8520792694655219489[80] = 0.0;
   out_8520792694655219489[81] = 0.0;
   out_8520792694655219489[82] = 0.0;
   out_8520792694655219489[83] = 0.0;
   out_8520792694655219489[84] = 0.0;
   out_8520792694655219489[85] = 0.0;
   out_8520792694655219489[86] = 0.0;
   out_8520792694655219489[87] = 0.0;
   out_8520792694655219489[88] = 0.0;
   out_8520792694655219489[89] = 0.0;
   out_8520792694655219489[90] = 0.0;
   out_8520792694655219489[91] = 0.0;
   out_8520792694655219489[92] = 0.0;
   out_8520792694655219489[93] = 0.0;
   out_8520792694655219489[94] = 0.0;
   out_8520792694655219489[95] = 1.0;
   out_8520792694655219489[96] = 0.0;
   out_8520792694655219489[97] = 0.0;
   out_8520792694655219489[98] = 0.0;
   out_8520792694655219489[99] = 0.0;
   out_8520792694655219489[100] = 0.0;
   out_8520792694655219489[101] = 0.0;
   out_8520792694655219489[102] = 0.0;
   out_8520792694655219489[103] = 0.0;
   out_8520792694655219489[104] = 0.0;
   out_8520792694655219489[105] = 0.0;
   out_8520792694655219489[106] = 0.0;
   out_8520792694655219489[107] = 0.0;
   out_8520792694655219489[108] = 0.0;
   out_8520792694655219489[109] = 0.0;
   out_8520792694655219489[110] = 0.0;
   out_8520792694655219489[111] = 0.0;
   out_8520792694655219489[112] = 0.0;
   out_8520792694655219489[113] = 0.0;
   out_8520792694655219489[114] = 1.0;
   out_8520792694655219489[115] = 0.0;
   out_8520792694655219489[116] = 0.0;
   out_8520792694655219489[117] = 0.0;
   out_8520792694655219489[118] = 0.0;
   out_8520792694655219489[119] = 0.0;
   out_8520792694655219489[120] = 0.0;
   out_8520792694655219489[121] = 0.0;
   out_8520792694655219489[122] = 0.0;
   out_8520792694655219489[123] = 0.0;
   out_8520792694655219489[124] = 0.0;
   out_8520792694655219489[125] = 0.0;
   out_8520792694655219489[126] = 0.0;
   out_8520792694655219489[127] = 0.0;
   out_8520792694655219489[128] = 0.0;
   out_8520792694655219489[129] = 0.0;
   out_8520792694655219489[130] = 0.0;
   out_8520792694655219489[131] = 0.0;
   out_8520792694655219489[132] = 0.0;
   out_8520792694655219489[133] = 1.0;
   out_8520792694655219489[134] = 0.0;
   out_8520792694655219489[135] = 0.0;
   out_8520792694655219489[136] = 0.0;
   out_8520792694655219489[137] = 0.0;
   out_8520792694655219489[138] = 0.0;
   out_8520792694655219489[139] = 0.0;
   out_8520792694655219489[140] = 0.0;
   out_8520792694655219489[141] = 0.0;
   out_8520792694655219489[142] = 0.0;
   out_8520792694655219489[143] = 0.0;
   out_8520792694655219489[144] = 0.0;
   out_8520792694655219489[145] = 0.0;
   out_8520792694655219489[146] = 0.0;
   out_8520792694655219489[147] = 0.0;
   out_8520792694655219489[148] = 0.0;
   out_8520792694655219489[149] = 0.0;
   out_8520792694655219489[150] = 0.0;
   out_8520792694655219489[151] = 0.0;
   out_8520792694655219489[152] = 1.0;
   out_8520792694655219489[153] = 0.0;
   out_8520792694655219489[154] = 0.0;
   out_8520792694655219489[155] = 0.0;
   out_8520792694655219489[156] = 0.0;
   out_8520792694655219489[157] = 0.0;
   out_8520792694655219489[158] = 0.0;
   out_8520792694655219489[159] = 0.0;
   out_8520792694655219489[160] = 0.0;
   out_8520792694655219489[161] = 0.0;
   out_8520792694655219489[162] = 0.0;
   out_8520792694655219489[163] = 0.0;
   out_8520792694655219489[164] = 0.0;
   out_8520792694655219489[165] = 0.0;
   out_8520792694655219489[166] = 0.0;
   out_8520792694655219489[167] = 0.0;
   out_8520792694655219489[168] = 0.0;
   out_8520792694655219489[169] = 0.0;
   out_8520792694655219489[170] = 0.0;
   out_8520792694655219489[171] = 1.0;
   out_8520792694655219489[172] = 0.0;
   out_8520792694655219489[173] = 0.0;
   out_8520792694655219489[174] = 0.0;
   out_8520792694655219489[175] = 0.0;
   out_8520792694655219489[176] = 0.0;
   out_8520792694655219489[177] = 0.0;
   out_8520792694655219489[178] = 0.0;
   out_8520792694655219489[179] = 0.0;
   out_8520792694655219489[180] = 0.0;
   out_8520792694655219489[181] = 0.0;
   out_8520792694655219489[182] = 0.0;
   out_8520792694655219489[183] = 0.0;
   out_8520792694655219489[184] = 0.0;
   out_8520792694655219489[185] = 0.0;
   out_8520792694655219489[186] = 0.0;
   out_8520792694655219489[187] = 0.0;
   out_8520792694655219489[188] = 0.0;
   out_8520792694655219489[189] = 0.0;
   out_8520792694655219489[190] = 1.0;
   out_8520792694655219489[191] = 0.0;
   out_8520792694655219489[192] = 0.0;
   out_8520792694655219489[193] = 0.0;
   out_8520792694655219489[194] = 0.0;
   out_8520792694655219489[195] = 0.0;
   out_8520792694655219489[196] = 0.0;
   out_8520792694655219489[197] = 0.0;
   out_8520792694655219489[198] = 0.0;
   out_8520792694655219489[199] = 0.0;
   out_8520792694655219489[200] = 0.0;
   out_8520792694655219489[201] = 0.0;
   out_8520792694655219489[202] = 0.0;
   out_8520792694655219489[203] = 0.0;
   out_8520792694655219489[204] = 0.0;
   out_8520792694655219489[205] = 0.0;
   out_8520792694655219489[206] = 0.0;
   out_8520792694655219489[207] = 0.0;
   out_8520792694655219489[208] = 0.0;
   out_8520792694655219489[209] = 1.0;
   out_8520792694655219489[210] = 0.0;
   out_8520792694655219489[211] = 0.0;
   out_8520792694655219489[212] = 0.0;
   out_8520792694655219489[213] = 0.0;
   out_8520792694655219489[214] = 0.0;
   out_8520792694655219489[215] = 0.0;
   out_8520792694655219489[216] = 0.0;
   out_8520792694655219489[217] = 0.0;
   out_8520792694655219489[218] = 0.0;
   out_8520792694655219489[219] = 0.0;
   out_8520792694655219489[220] = 0.0;
   out_8520792694655219489[221] = 0.0;
   out_8520792694655219489[222] = 0.0;
   out_8520792694655219489[223] = 0.0;
   out_8520792694655219489[224] = 0.0;
   out_8520792694655219489[225] = 0.0;
   out_8520792694655219489[226] = 0.0;
   out_8520792694655219489[227] = 0.0;
   out_8520792694655219489[228] = 1.0;
   out_8520792694655219489[229] = 0.0;
   out_8520792694655219489[230] = 0.0;
   out_8520792694655219489[231] = 0.0;
   out_8520792694655219489[232] = 0.0;
   out_8520792694655219489[233] = 0.0;
   out_8520792694655219489[234] = 0.0;
   out_8520792694655219489[235] = 0.0;
   out_8520792694655219489[236] = 0.0;
   out_8520792694655219489[237] = 0.0;
   out_8520792694655219489[238] = 0.0;
   out_8520792694655219489[239] = 0.0;
   out_8520792694655219489[240] = 0.0;
   out_8520792694655219489[241] = 0.0;
   out_8520792694655219489[242] = 0.0;
   out_8520792694655219489[243] = 0.0;
   out_8520792694655219489[244] = 0.0;
   out_8520792694655219489[245] = 0.0;
   out_8520792694655219489[246] = 0.0;
   out_8520792694655219489[247] = 1.0;
   out_8520792694655219489[248] = 0.0;
   out_8520792694655219489[249] = 0.0;
   out_8520792694655219489[250] = 0.0;
   out_8520792694655219489[251] = 0.0;
   out_8520792694655219489[252] = 0.0;
   out_8520792694655219489[253] = 0.0;
   out_8520792694655219489[254] = 0.0;
   out_8520792694655219489[255] = 0.0;
   out_8520792694655219489[256] = 0.0;
   out_8520792694655219489[257] = 0.0;
   out_8520792694655219489[258] = 0.0;
   out_8520792694655219489[259] = 0.0;
   out_8520792694655219489[260] = 0.0;
   out_8520792694655219489[261] = 0.0;
   out_8520792694655219489[262] = 0.0;
   out_8520792694655219489[263] = 0.0;
   out_8520792694655219489[264] = 0.0;
   out_8520792694655219489[265] = 0.0;
   out_8520792694655219489[266] = 1.0;
   out_8520792694655219489[267] = 0.0;
   out_8520792694655219489[268] = 0.0;
   out_8520792694655219489[269] = 0.0;
   out_8520792694655219489[270] = 0.0;
   out_8520792694655219489[271] = 0.0;
   out_8520792694655219489[272] = 0.0;
   out_8520792694655219489[273] = 0.0;
   out_8520792694655219489[274] = 0.0;
   out_8520792694655219489[275] = 0.0;
   out_8520792694655219489[276] = 0.0;
   out_8520792694655219489[277] = 0.0;
   out_8520792694655219489[278] = 0.0;
   out_8520792694655219489[279] = 0.0;
   out_8520792694655219489[280] = 0.0;
   out_8520792694655219489[281] = 0.0;
   out_8520792694655219489[282] = 0.0;
   out_8520792694655219489[283] = 0.0;
   out_8520792694655219489[284] = 0.0;
   out_8520792694655219489[285] = 1.0;
   out_8520792694655219489[286] = 0.0;
   out_8520792694655219489[287] = 0.0;
   out_8520792694655219489[288] = 0.0;
   out_8520792694655219489[289] = 0.0;
   out_8520792694655219489[290] = 0.0;
   out_8520792694655219489[291] = 0.0;
   out_8520792694655219489[292] = 0.0;
   out_8520792694655219489[293] = 0.0;
   out_8520792694655219489[294] = 0.0;
   out_8520792694655219489[295] = 0.0;
   out_8520792694655219489[296] = 0.0;
   out_8520792694655219489[297] = 0.0;
   out_8520792694655219489[298] = 0.0;
   out_8520792694655219489[299] = 0.0;
   out_8520792694655219489[300] = 0.0;
   out_8520792694655219489[301] = 0.0;
   out_8520792694655219489[302] = 0.0;
   out_8520792694655219489[303] = 0.0;
   out_8520792694655219489[304] = 1.0;
   out_8520792694655219489[305] = 0.0;
   out_8520792694655219489[306] = 0.0;
   out_8520792694655219489[307] = 0.0;
   out_8520792694655219489[308] = 0.0;
   out_8520792694655219489[309] = 0.0;
   out_8520792694655219489[310] = 0.0;
   out_8520792694655219489[311] = 0.0;
   out_8520792694655219489[312] = 0.0;
   out_8520792694655219489[313] = 0.0;
   out_8520792694655219489[314] = 0.0;
   out_8520792694655219489[315] = 0.0;
   out_8520792694655219489[316] = 0.0;
   out_8520792694655219489[317] = 0.0;
   out_8520792694655219489[318] = 0.0;
   out_8520792694655219489[319] = 0.0;
   out_8520792694655219489[320] = 0.0;
   out_8520792694655219489[321] = 0.0;
   out_8520792694655219489[322] = 0.0;
   out_8520792694655219489[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_6380928529282589424) {
   out_6380928529282589424[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_6380928529282589424[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_6380928529282589424[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_6380928529282589424[3] = dt*state[12] + state[3];
   out_6380928529282589424[4] = dt*state[13] + state[4];
   out_6380928529282589424[5] = dt*state[14] + state[5];
   out_6380928529282589424[6] = state[6];
   out_6380928529282589424[7] = state[7];
   out_6380928529282589424[8] = state[8];
   out_6380928529282589424[9] = state[9];
   out_6380928529282589424[10] = state[10];
   out_6380928529282589424[11] = state[11];
   out_6380928529282589424[12] = state[12];
   out_6380928529282589424[13] = state[13];
   out_6380928529282589424[14] = state[14];
   out_6380928529282589424[15] = state[15];
   out_6380928529282589424[16] = state[16];
   out_6380928529282589424[17] = state[17];
}
void F_fun(double *state, double dt, double *out_5284541205440248080) {
   out_5284541205440248080[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5284541205440248080[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5284541205440248080[2] = 0;
   out_5284541205440248080[3] = 0;
   out_5284541205440248080[4] = 0;
   out_5284541205440248080[5] = 0;
   out_5284541205440248080[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5284541205440248080[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5284541205440248080[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_5284541205440248080[9] = 0;
   out_5284541205440248080[10] = 0;
   out_5284541205440248080[11] = 0;
   out_5284541205440248080[12] = 0;
   out_5284541205440248080[13] = 0;
   out_5284541205440248080[14] = 0;
   out_5284541205440248080[15] = 0;
   out_5284541205440248080[16] = 0;
   out_5284541205440248080[17] = 0;
   out_5284541205440248080[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5284541205440248080[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5284541205440248080[20] = 0;
   out_5284541205440248080[21] = 0;
   out_5284541205440248080[22] = 0;
   out_5284541205440248080[23] = 0;
   out_5284541205440248080[24] = 0;
   out_5284541205440248080[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5284541205440248080[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_5284541205440248080[27] = 0;
   out_5284541205440248080[28] = 0;
   out_5284541205440248080[29] = 0;
   out_5284541205440248080[30] = 0;
   out_5284541205440248080[31] = 0;
   out_5284541205440248080[32] = 0;
   out_5284541205440248080[33] = 0;
   out_5284541205440248080[34] = 0;
   out_5284541205440248080[35] = 0;
   out_5284541205440248080[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5284541205440248080[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5284541205440248080[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5284541205440248080[39] = 0;
   out_5284541205440248080[40] = 0;
   out_5284541205440248080[41] = 0;
   out_5284541205440248080[42] = 0;
   out_5284541205440248080[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5284541205440248080[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_5284541205440248080[45] = 0;
   out_5284541205440248080[46] = 0;
   out_5284541205440248080[47] = 0;
   out_5284541205440248080[48] = 0;
   out_5284541205440248080[49] = 0;
   out_5284541205440248080[50] = 0;
   out_5284541205440248080[51] = 0;
   out_5284541205440248080[52] = 0;
   out_5284541205440248080[53] = 0;
   out_5284541205440248080[54] = 0;
   out_5284541205440248080[55] = 0;
   out_5284541205440248080[56] = 0;
   out_5284541205440248080[57] = 1;
   out_5284541205440248080[58] = 0;
   out_5284541205440248080[59] = 0;
   out_5284541205440248080[60] = 0;
   out_5284541205440248080[61] = 0;
   out_5284541205440248080[62] = 0;
   out_5284541205440248080[63] = 0;
   out_5284541205440248080[64] = 0;
   out_5284541205440248080[65] = 0;
   out_5284541205440248080[66] = dt;
   out_5284541205440248080[67] = 0;
   out_5284541205440248080[68] = 0;
   out_5284541205440248080[69] = 0;
   out_5284541205440248080[70] = 0;
   out_5284541205440248080[71] = 0;
   out_5284541205440248080[72] = 0;
   out_5284541205440248080[73] = 0;
   out_5284541205440248080[74] = 0;
   out_5284541205440248080[75] = 0;
   out_5284541205440248080[76] = 1;
   out_5284541205440248080[77] = 0;
   out_5284541205440248080[78] = 0;
   out_5284541205440248080[79] = 0;
   out_5284541205440248080[80] = 0;
   out_5284541205440248080[81] = 0;
   out_5284541205440248080[82] = 0;
   out_5284541205440248080[83] = 0;
   out_5284541205440248080[84] = 0;
   out_5284541205440248080[85] = dt;
   out_5284541205440248080[86] = 0;
   out_5284541205440248080[87] = 0;
   out_5284541205440248080[88] = 0;
   out_5284541205440248080[89] = 0;
   out_5284541205440248080[90] = 0;
   out_5284541205440248080[91] = 0;
   out_5284541205440248080[92] = 0;
   out_5284541205440248080[93] = 0;
   out_5284541205440248080[94] = 0;
   out_5284541205440248080[95] = 1;
   out_5284541205440248080[96] = 0;
   out_5284541205440248080[97] = 0;
   out_5284541205440248080[98] = 0;
   out_5284541205440248080[99] = 0;
   out_5284541205440248080[100] = 0;
   out_5284541205440248080[101] = 0;
   out_5284541205440248080[102] = 0;
   out_5284541205440248080[103] = 0;
   out_5284541205440248080[104] = dt;
   out_5284541205440248080[105] = 0;
   out_5284541205440248080[106] = 0;
   out_5284541205440248080[107] = 0;
   out_5284541205440248080[108] = 0;
   out_5284541205440248080[109] = 0;
   out_5284541205440248080[110] = 0;
   out_5284541205440248080[111] = 0;
   out_5284541205440248080[112] = 0;
   out_5284541205440248080[113] = 0;
   out_5284541205440248080[114] = 1;
   out_5284541205440248080[115] = 0;
   out_5284541205440248080[116] = 0;
   out_5284541205440248080[117] = 0;
   out_5284541205440248080[118] = 0;
   out_5284541205440248080[119] = 0;
   out_5284541205440248080[120] = 0;
   out_5284541205440248080[121] = 0;
   out_5284541205440248080[122] = 0;
   out_5284541205440248080[123] = 0;
   out_5284541205440248080[124] = 0;
   out_5284541205440248080[125] = 0;
   out_5284541205440248080[126] = 0;
   out_5284541205440248080[127] = 0;
   out_5284541205440248080[128] = 0;
   out_5284541205440248080[129] = 0;
   out_5284541205440248080[130] = 0;
   out_5284541205440248080[131] = 0;
   out_5284541205440248080[132] = 0;
   out_5284541205440248080[133] = 1;
   out_5284541205440248080[134] = 0;
   out_5284541205440248080[135] = 0;
   out_5284541205440248080[136] = 0;
   out_5284541205440248080[137] = 0;
   out_5284541205440248080[138] = 0;
   out_5284541205440248080[139] = 0;
   out_5284541205440248080[140] = 0;
   out_5284541205440248080[141] = 0;
   out_5284541205440248080[142] = 0;
   out_5284541205440248080[143] = 0;
   out_5284541205440248080[144] = 0;
   out_5284541205440248080[145] = 0;
   out_5284541205440248080[146] = 0;
   out_5284541205440248080[147] = 0;
   out_5284541205440248080[148] = 0;
   out_5284541205440248080[149] = 0;
   out_5284541205440248080[150] = 0;
   out_5284541205440248080[151] = 0;
   out_5284541205440248080[152] = 1;
   out_5284541205440248080[153] = 0;
   out_5284541205440248080[154] = 0;
   out_5284541205440248080[155] = 0;
   out_5284541205440248080[156] = 0;
   out_5284541205440248080[157] = 0;
   out_5284541205440248080[158] = 0;
   out_5284541205440248080[159] = 0;
   out_5284541205440248080[160] = 0;
   out_5284541205440248080[161] = 0;
   out_5284541205440248080[162] = 0;
   out_5284541205440248080[163] = 0;
   out_5284541205440248080[164] = 0;
   out_5284541205440248080[165] = 0;
   out_5284541205440248080[166] = 0;
   out_5284541205440248080[167] = 0;
   out_5284541205440248080[168] = 0;
   out_5284541205440248080[169] = 0;
   out_5284541205440248080[170] = 0;
   out_5284541205440248080[171] = 1;
   out_5284541205440248080[172] = 0;
   out_5284541205440248080[173] = 0;
   out_5284541205440248080[174] = 0;
   out_5284541205440248080[175] = 0;
   out_5284541205440248080[176] = 0;
   out_5284541205440248080[177] = 0;
   out_5284541205440248080[178] = 0;
   out_5284541205440248080[179] = 0;
   out_5284541205440248080[180] = 0;
   out_5284541205440248080[181] = 0;
   out_5284541205440248080[182] = 0;
   out_5284541205440248080[183] = 0;
   out_5284541205440248080[184] = 0;
   out_5284541205440248080[185] = 0;
   out_5284541205440248080[186] = 0;
   out_5284541205440248080[187] = 0;
   out_5284541205440248080[188] = 0;
   out_5284541205440248080[189] = 0;
   out_5284541205440248080[190] = 1;
   out_5284541205440248080[191] = 0;
   out_5284541205440248080[192] = 0;
   out_5284541205440248080[193] = 0;
   out_5284541205440248080[194] = 0;
   out_5284541205440248080[195] = 0;
   out_5284541205440248080[196] = 0;
   out_5284541205440248080[197] = 0;
   out_5284541205440248080[198] = 0;
   out_5284541205440248080[199] = 0;
   out_5284541205440248080[200] = 0;
   out_5284541205440248080[201] = 0;
   out_5284541205440248080[202] = 0;
   out_5284541205440248080[203] = 0;
   out_5284541205440248080[204] = 0;
   out_5284541205440248080[205] = 0;
   out_5284541205440248080[206] = 0;
   out_5284541205440248080[207] = 0;
   out_5284541205440248080[208] = 0;
   out_5284541205440248080[209] = 1;
   out_5284541205440248080[210] = 0;
   out_5284541205440248080[211] = 0;
   out_5284541205440248080[212] = 0;
   out_5284541205440248080[213] = 0;
   out_5284541205440248080[214] = 0;
   out_5284541205440248080[215] = 0;
   out_5284541205440248080[216] = 0;
   out_5284541205440248080[217] = 0;
   out_5284541205440248080[218] = 0;
   out_5284541205440248080[219] = 0;
   out_5284541205440248080[220] = 0;
   out_5284541205440248080[221] = 0;
   out_5284541205440248080[222] = 0;
   out_5284541205440248080[223] = 0;
   out_5284541205440248080[224] = 0;
   out_5284541205440248080[225] = 0;
   out_5284541205440248080[226] = 0;
   out_5284541205440248080[227] = 0;
   out_5284541205440248080[228] = 1;
   out_5284541205440248080[229] = 0;
   out_5284541205440248080[230] = 0;
   out_5284541205440248080[231] = 0;
   out_5284541205440248080[232] = 0;
   out_5284541205440248080[233] = 0;
   out_5284541205440248080[234] = 0;
   out_5284541205440248080[235] = 0;
   out_5284541205440248080[236] = 0;
   out_5284541205440248080[237] = 0;
   out_5284541205440248080[238] = 0;
   out_5284541205440248080[239] = 0;
   out_5284541205440248080[240] = 0;
   out_5284541205440248080[241] = 0;
   out_5284541205440248080[242] = 0;
   out_5284541205440248080[243] = 0;
   out_5284541205440248080[244] = 0;
   out_5284541205440248080[245] = 0;
   out_5284541205440248080[246] = 0;
   out_5284541205440248080[247] = 1;
   out_5284541205440248080[248] = 0;
   out_5284541205440248080[249] = 0;
   out_5284541205440248080[250] = 0;
   out_5284541205440248080[251] = 0;
   out_5284541205440248080[252] = 0;
   out_5284541205440248080[253] = 0;
   out_5284541205440248080[254] = 0;
   out_5284541205440248080[255] = 0;
   out_5284541205440248080[256] = 0;
   out_5284541205440248080[257] = 0;
   out_5284541205440248080[258] = 0;
   out_5284541205440248080[259] = 0;
   out_5284541205440248080[260] = 0;
   out_5284541205440248080[261] = 0;
   out_5284541205440248080[262] = 0;
   out_5284541205440248080[263] = 0;
   out_5284541205440248080[264] = 0;
   out_5284541205440248080[265] = 0;
   out_5284541205440248080[266] = 1;
   out_5284541205440248080[267] = 0;
   out_5284541205440248080[268] = 0;
   out_5284541205440248080[269] = 0;
   out_5284541205440248080[270] = 0;
   out_5284541205440248080[271] = 0;
   out_5284541205440248080[272] = 0;
   out_5284541205440248080[273] = 0;
   out_5284541205440248080[274] = 0;
   out_5284541205440248080[275] = 0;
   out_5284541205440248080[276] = 0;
   out_5284541205440248080[277] = 0;
   out_5284541205440248080[278] = 0;
   out_5284541205440248080[279] = 0;
   out_5284541205440248080[280] = 0;
   out_5284541205440248080[281] = 0;
   out_5284541205440248080[282] = 0;
   out_5284541205440248080[283] = 0;
   out_5284541205440248080[284] = 0;
   out_5284541205440248080[285] = 1;
   out_5284541205440248080[286] = 0;
   out_5284541205440248080[287] = 0;
   out_5284541205440248080[288] = 0;
   out_5284541205440248080[289] = 0;
   out_5284541205440248080[290] = 0;
   out_5284541205440248080[291] = 0;
   out_5284541205440248080[292] = 0;
   out_5284541205440248080[293] = 0;
   out_5284541205440248080[294] = 0;
   out_5284541205440248080[295] = 0;
   out_5284541205440248080[296] = 0;
   out_5284541205440248080[297] = 0;
   out_5284541205440248080[298] = 0;
   out_5284541205440248080[299] = 0;
   out_5284541205440248080[300] = 0;
   out_5284541205440248080[301] = 0;
   out_5284541205440248080[302] = 0;
   out_5284541205440248080[303] = 0;
   out_5284541205440248080[304] = 1;
   out_5284541205440248080[305] = 0;
   out_5284541205440248080[306] = 0;
   out_5284541205440248080[307] = 0;
   out_5284541205440248080[308] = 0;
   out_5284541205440248080[309] = 0;
   out_5284541205440248080[310] = 0;
   out_5284541205440248080[311] = 0;
   out_5284541205440248080[312] = 0;
   out_5284541205440248080[313] = 0;
   out_5284541205440248080[314] = 0;
   out_5284541205440248080[315] = 0;
   out_5284541205440248080[316] = 0;
   out_5284541205440248080[317] = 0;
   out_5284541205440248080[318] = 0;
   out_5284541205440248080[319] = 0;
   out_5284541205440248080[320] = 0;
   out_5284541205440248080[321] = 0;
   out_5284541205440248080[322] = 0;
   out_5284541205440248080[323] = 1;
}
void h_4(double *state, double *unused, double *out_8686354161358502720) {
   out_8686354161358502720[0] = state[6] + state[9];
   out_8686354161358502720[1] = state[7] + state[10];
   out_8686354161358502720[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_912966959140647635) {
   out_912966959140647635[0] = 0;
   out_912966959140647635[1] = 0;
   out_912966959140647635[2] = 0;
   out_912966959140647635[3] = 0;
   out_912966959140647635[4] = 0;
   out_912966959140647635[5] = 0;
   out_912966959140647635[6] = 1;
   out_912966959140647635[7] = 0;
   out_912966959140647635[8] = 0;
   out_912966959140647635[9] = 1;
   out_912966959140647635[10] = 0;
   out_912966959140647635[11] = 0;
   out_912966959140647635[12] = 0;
   out_912966959140647635[13] = 0;
   out_912966959140647635[14] = 0;
   out_912966959140647635[15] = 0;
   out_912966959140647635[16] = 0;
   out_912966959140647635[17] = 0;
   out_912966959140647635[18] = 0;
   out_912966959140647635[19] = 0;
   out_912966959140647635[20] = 0;
   out_912966959140647635[21] = 0;
   out_912966959140647635[22] = 0;
   out_912966959140647635[23] = 0;
   out_912966959140647635[24] = 0;
   out_912966959140647635[25] = 1;
   out_912966959140647635[26] = 0;
   out_912966959140647635[27] = 0;
   out_912966959140647635[28] = 1;
   out_912966959140647635[29] = 0;
   out_912966959140647635[30] = 0;
   out_912966959140647635[31] = 0;
   out_912966959140647635[32] = 0;
   out_912966959140647635[33] = 0;
   out_912966959140647635[34] = 0;
   out_912966959140647635[35] = 0;
   out_912966959140647635[36] = 0;
   out_912966959140647635[37] = 0;
   out_912966959140647635[38] = 0;
   out_912966959140647635[39] = 0;
   out_912966959140647635[40] = 0;
   out_912966959140647635[41] = 0;
   out_912966959140647635[42] = 0;
   out_912966959140647635[43] = 0;
   out_912966959140647635[44] = 1;
   out_912966959140647635[45] = 0;
   out_912966959140647635[46] = 0;
   out_912966959140647635[47] = 1;
   out_912966959140647635[48] = 0;
   out_912966959140647635[49] = 0;
   out_912966959140647635[50] = 0;
   out_912966959140647635[51] = 0;
   out_912966959140647635[52] = 0;
   out_912966959140647635[53] = 0;
}
void h_10(double *state, double *unused, double *out_1519766485933086034) {
   out_1519766485933086034[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_1519766485933086034[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_1519766485933086034[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_1539830353336915131) {
   out_1539830353336915131[0] = 0;
   out_1539830353336915131[1] = 9.8100000000000005*cos(state[1]);
   out_1539830353336915131[2] = 0;
   out_1539830353336915131[3] = 0;
   out_1539830353336915131[4] = -state[8];
   out_1539830353336915131[5] = state[7];
   out_1539830353336915131[6] = 0;
   out_1539830353336915131[7] = state[5];
   out_1539830353336915131[8] = -state[4];
   out_1539830353336915131[9] = 0;
   out_1539830353336915131[10] = 0;
   out_1539830353336915131[11] = 0;
   out_1539830353336915131[12] = 1;
   out_1539830353336915131[13] = 0;
   out_1539830353336915131[14] = 0;
   out_1539830353336915131[15] = 1;
   out_1539830353336915131[16] = 0;
   out_1539830353336915131[17] = 0;
   out_1539830353336915131[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_1539830353336915131[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_1539830353336915131[20] = 0;
   out_1539830353336915131[21] = state[8];
   out_1539830353336915131[22] = 0;
   out_1539830353336915131[23] = -state[6];
   out_1539830353336915131[24] = -state[5];
   out_1539830353336915131[25] = 0;
   out_1539830353336915131[26] = state[3];
   out_1539830353336915131[27] = 0;
   out_1539830353336915131[28] = 0;
   out_1539830353336915131[29] = 0;
   out_1539830353336915131[30] = 0;
   out_1539830353336915131[31] = 1;
   out_1539830353336915131[32] = 0;
   out_1539830353336915131[33] = 0;
   out_1539830353336915131[34] = 1;
   out_1539830353336915131[35] = 0;
   out_1539830353336915131[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_1539830353336915131[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_1539830353336915131[38] = 0;
   out_1539830353336915131[39] = -state[7];
   out_1539830353336915131[40] = state[6];
   out_1539830353336915131[41] = 0;
   out_1539830353336915131[42] = state[4];
   out_1539830353336915131[43] = -state[3];
   out_1539830353336915131[44] = 0;
   out_1539830353336915131[45] = 0;
   out_1539830353336915131[46] = 0;
   out_1539830353336915131[47] = 0;
   out_1539830353336915131[48] = 0;
   out_1539830353336915131[49] = 0;
   out_1539830353336915131[50] = 1;
   out_1539830353336915131[51] = 0;
   out_1539830353336915131[52] = 0;
   out_1539830353336915131[53] = 1;
}
void h_13(double *state, double *unused, double *out_4490901363076677977) {
   out_4490901363076677977[0] = state[3];
   out_4490901363076677977[1] = state[4];
   out_4490901363076677977[2] = state[5];
}
void H_13(double *state, double *unused, double *out_2299306866191685166) {
   out_2299306866191685166[0] = 0;
   out_2299306866191685166[1] = 0;
   out_2299306866191685166[2] = 0;
   out_2299306866191685166[3] = 1;
   out_2299306866191685166[4] = 0;
   out_2299306866191685166[5] = 0;
   out_2299306866191685166[6] = 0;
   out_2299306866191685166[7] = 0;
   out_2299306866191685166[8] = 0;
   out_2299306866191685166[9] = 0;
   out_2299306866191685166[10] = 0;
   out_2299306866191685166[11] = 0;
   out_2299306866191685166[12] = 0;
   out_2299306866191685166[13] = 0;
   out_2299306866191685166[14] = 0;
   out_2299306866191685166[15] = 0;
   out_2299306866191685166[16] = 0;
   out_2299306866191685166[17] = 0;
   out_2299306866191685166[18] = 0;
   out_2299306866191685166[19] = 0;
   out_2299306866191685166[20] = 0;
   out_2299306866191685166[21] = 0;
   out_2299306866191685166[22] = 1;
   out_2299306866191685166[23] = 0;
   out_2299306866191685166[24] = 0;
   out_2299306866191685166[25] = 0;
   out_2299306866191685166[26] = 0;
   out_2299306866191685166[27] = 0;
   out_2299306866191685166[28] = 0;
   out_2299306866191685166[29] = 0;
   out_2299306866191685166[30] = 0;
   out_2299306866191685166[31] = 0;
   out_2299306866191685166[32] = 0;
   out_2299306866191685166[33] = 0;
   out_2299306866191685166[34] = 0;
   out_2299306866191685166[35] = 0;
   out_2299306866191685166[36] = 0;
   out_2299306866191685166[37] = 0;
   out_2299306866191685166[38] = 0;
   out_2299306866191685166[39] = 0;
   out_2299306866191685166[40] = 0;
   out_2299306866191685166[41] = 1;
   out_2299306866191685166[42] = 0;
   out_2299306866191685166[43] = 0;
   out_2299306866191685166[44] = 0;
   out_2299306866191685166[45] = 0;
   out_2299306866191685166[46] = 0;
   out_2299306866191685166[47] = 0;
   out_2299306866191685166[48] = 0;
   out_2299306866191685166[49] = 0;
   out_2299306866191685166[50] = 0;
   out_2299306866191685166[51] = 0;
   out_2299306866191685166[52] = 0;
   out_2299306866191685166[53] = 0;
}
void h_14(double *state, double *unused, double *out_6156122591604846564) {
   out_6156122591604846564[0] = state[6];
   out_6156122591604846564[1] = state[7];
   out_6156122591604846564[2] = state[8];
}
void H_14(double *state, double *unused, double *out_3050273897198836894) {
   out_3050273897198836894[0] = 0;
   out_3050273897198836894[1] = 0;
   out_3050273897198836894[2] = 0;
   out_3050273897198836894[3] = 0;
   out_3050273897198836894[4] = 0;
   out_3050273897198836894[5] = 0;
   out_3050273897198836894[6] = 1;
   out_3050273897198836894[7] = 0;
   out_3050273897198836894[8] = 0;
   out_3050273897198836894[9] = 0;
   out_3050273897198836894[10] = 0;
   out_3050273897198836894[11] = 0;
   out_3050273897198836894[12] = 0;
   out_3050273897198836894[13] = 0;
   out_3050273897198836894[14] = 0;
   out_3050273897198836894[15] = 0;
   out_3050273897198836894[16] = 0;
   out_3050273897198836894[17] = 0;
   out_3050273897198836894[18] = 0;
   out_3050273897198836894[19] = 0;
   out_3050273897198836894[20] = 0;
   out_3050273897198836894[21] = 0;
   out_3050273897198836894[22] = 0;
   out_3050273897198836894[23] = 0;
   out_3050273897198836894[24] = 0;
   out_3050273897198836894[25] = 1;
   out_3050273897198836894[26] = 0;
   out_3050273897198836894[27] = 0;
   out_3050273897198836894[28] = 0;
   out_3050273897198836894[29] = 0;
   out_3050273897198836894[30] = 0;
   out_3050273897198836894[31] = 0;
   out_3050273897198836894[32] = 0;
   out_3050273897198836894[33] = 0;
   out_3050273897198836894[34] = 0;
   out_3050273897198836894[35] = 0;
   out_3050273897198836894[36] = 0;
   out_3050273897198836894[37] = 0;
   out_3050273897198836894[38] = 0;
   out_3050273897198836894[39] = 0;
   out_3050273897198836894[40] = 0;
   out_3050273897198836894[41] = 0;
   out_3050273897198836894[42] = 0;
   out_3050273897198836894[43] = 0;
   out_3050273897198836894[44] = 1;
   out_3050273897198836894[45] = 0;
   out_3050273897198836894[46] = 0;
   out_3050273897198836894[47] = 0;
   out_3050273897198836894[48] = 0;
   out_3050273897198836894[49] = 0;
   out_3050273897198836894[50] = 0;
   out_3050273897198836894[51] = 0;
   out_3050273897198836894[52] = 0;
   out_3050273897198836894[53] = 0;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_5015389597371492192) {
  err_fun(nom_x, delta_x, out_5015389597371492192);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_1171301740521054486) {
  inv_err_fun(nom_x, true_x, out_1171301740521054486);
}
void pose_H_mod_fun(double *state, double *out_8520792694655219489) {
  H_mod_fun(state, out_8520792694655219489);
}
void pose_f_fun(double *state, double dt, double *out_6380928529282589424) {
  f_fun(state,  dt, out_6380928529282589424);
}
void pose_F_fun(double *state, double dt, double *out_5284541205440248080) {
  F_fun(state,  dt, out_5284541205440248080);
}
void pose_h_4(double *state, double *unused, double *out_8686354161358502720) {
  h_4(state, unused, out_8686354161358502720);
}
void pose_H_4(double *state, double *unused, double *out_912966959140647635) {
  H_4(state, unused, out_912966959140647635);
}
void pose_h_10(double *state, double *unused, double *out_1519766485933086034) {
  h_10(state, unused, out_1519766485933086034);
}
void pose_H_10(double *state, double *unused, double *out_1539830353336915131) {
  H_10(state, unused, out_1539830353336915131);
}
void pose_h_13(double *state, double *unused, double *out_4490901363076677977) {
  h_13(state, unused, out_4490901363076677977);
}
void pose_H_13(double *state, double *unused, double *out_2299306866191685166) {
  H_13(state, unused, out_2299306866191685166);
}
void pose_h_14(double *state, double *unused, double *out_6156122591604846564) {
  h_14(state, unused, out_6156122591604846564);
}
void pose_H_14(double *state, double *unused, double *out_3050273897198836894) {
  H_14(state, unused, out_3050273897198836894);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
